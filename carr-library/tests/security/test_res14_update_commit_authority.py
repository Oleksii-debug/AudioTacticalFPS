"""Synthetic package/installer boundaries; real journals, file moves and hashes."""
from contextlib import contextmanager, nullcontext
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from carr_library import library_backup, managed_installation as proof_protocol
from carr_library.ingest import writer_guard
from carr_library.security import installation, managed_installation
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.anchors import Anchor
from carr_library.security.updates import Release, UpdateCancelled


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_record(transaction):
    return json.loads(transaction.journal.read_bytes())


def write_program(root, label):
    root.mkdir(exist_ok=True, parents=True)
    payload = label.encode('ascii')
    (root / 'version.txt').write_bytes(payload)
    raw = json_bytes({'files': {'version.txt': digest(payload)}, 'version': label})
    (root / 'bundle-manifest.json').write_bytes(raw)
    return digest(raw)


def verify_program(root, *, manifest_bytes=None):
    raw = ((root / 'bundle-manifest.json').read_bytes() if manifest_bytes is None else manifest_bytes)
    manifest = json.loads(raw)
    for name, value in manifest['files'].items():
        if digest((root / name).read_bytes()) != value:
            raise TrustError('Synthetic payload changed.')
    return digest(raw)


class ProtectedStore:
    def __init__(self, value, emit):
        self.value = value
        self.emit = emit
        self.commits = 0

    def load(self):
        return self.value

    def compare_and_set(self, expected, replacement, *, guard=lambda: None):
        assert expected == self.value
        self.emit('anchor-guard')
        guard()
        self.value = replacement
        self.commits += 1
        self.emit('anchor-committed')


class PortableAdapter:
    def __init__(self, emit):
        self.emit = emit
        self.checked = 0
        self.activated = 0

    def verify(self, root):
        result = verify_program(root)
        self.emit('verify:' + (root / 'version.txt').read_text())
        return result

    def prepare(self, root, release):
        self.emit('prepare')

    def activate(self, root, release):
        self.activated += 1
        self.emit('activate')

    def health(self, root, release):
        self.checked += 1
        self.emit('health')
        return (root / 'version.txt').read_text() == chr(64 + release.build)


class ManagedAdapter:
    def __init__(self, emit):
        self.emit = emit
        self.activated = 0
        self.checked = 0
        self.maintenance = self

    def installation_lease(self, root, *, exclusive):
        assert exclusive
        return nullcontext('test-exclusive-owner')

    def verify_current(self, root):
        marker = json.loads((root / 'marker.json').read_bytes())
        if marker['state'] != 'complete' or verify_program(root / 'app') != marker['bundle_sha256']:
            raise TrustError('Synthetic managed program changed.')
        self.emit('verify:' + (root / 'app' / 'version.txt').read_text())
        return marker

    def capture(self, root, stage, previous, release, token):
        previous.mkdir()
        old = json.loads((root / 'marker.json').read_bytes())
        (previous / 'marker.json').write_bytes(json_bytes(old))
        label = (stage / 'version.txt').read_text()
        proof = {'schema': proof_protocol.PROOF_SCHEMA, 'root': str(root), 'transaction': token,
                 'old': {key: old[key] for key in ('bundle_sha256', 'setup_sha256', 'owner_sha256')},
                 'new': {'bundle_sha256': verify_program(stage), 'setup_sha256': digest(label.encode()),
                         'source_commit': release.source_commit, 'version': release.version}}
        raw = proof_protocol.encode_proof(proof)
        (previous / proof_protocol.PROOF_FILE).write_bytes(raw)
        self.emit('capture')
        return digest(raw), digest(b'wrapper-fixture')

    def activate(self, root, stage, release, proof_file, proof_sha256, owner, cancelled):
        proof = proof_protocol.decode_proof(proof_file.read_bytes(), proof_sha256)
        (root / 'app').rename(proof_file.parent / 'app')
        shutil.copytree(stage, root / 'app')
        marker = {key: proof['new'][key] for key in ('bundle_sha256', 'setup_sha256')}
        marker.update(state='updating', owner_sha256=digest(b'new-owner'))
        (root / 'marker.json').write_bytes(json_bytes(marker))
        self.activated += 1
        self.emit('activate')

    def health(self, root, stage, release):
        self.checked += 1
        self.emit('health')
        return (root / 'app' / 'version.txt').read_text() == chr(64 + release.build)

    def finish_upgrade(self, root, *, proof_file, proof_sha256, owner):
        marker = json.loads((root / 'marker.json').read_bytes())
        marker['state'] = 'complete'
        (root / 'marker.json').write_bytes(json_bytes(marker))
        self.emit('finish-upgrade')

    def restore(self, root, proof_file, proof_sha256, wrapper_sha256, owner):
        proof = proof_protocol.decode_proof(proof_file.read_bytes(), proof_sha256)
        retained = proof_file.parent / 'app'
        if retained.exists():
            failed = proof_protocol.failed_path(proof)
            failed.mkdir(exist_ok=True)
            (root / 'app').rename(failed / 'app')
            retained.rename(root / 'app')
        (root / 'marker.json').write_bytes((proof_file.parent / 'marker.json').read_bytes())
        self.verify_current(root)
        self.emit('restore')


class Scenario:
    def __init__(self, tmp_path, monkeypatch, kind):
        self.kind = kind
        self.stop = False
        self.events = []
        self.stop_at = None
        self.effect = None
        self.app = SimpleNamespace(root=tmp_path / 'research')
        self.app.root.mkdir()
        self.data = self.app.root / 'library.txt'
        self.data.write_bytes(b'owner research untouched')
        self.initial = Anchor(1, digest(b'archive-A'), 1000)
        self.anchor = ProtectedStore(self.initial, self.emit)
        self.policy = SimpleNamespace(product='resonance', channel='stable', data_schema=1,
                                      current_build=1, max_package_bytes=1024**3)
        self.root = tmp_path / 'program'
        self.installed = self.root / 'app' if kind == 'managed' else self.root
        initial_manifest = write_program(self.installed, 'A')
        if kind == 'managed':
            (self.root / 'marker.json').write_bytes(json_bytes(dict(state='complete',
                bundle_sha256=initial_manifest, setup_sha256=digest(b'A'), owner_sha256=digest(b'old-owner'))))
        self.adapter = ManagedAdapter(self.emit) if kind == 'managed' else PortableAdapter(self.emit)
        cls = managed_installation.ManagedUpdateTransaction if kind == 'managed' else installation.UpdateTransaction

        @contextmanager
        def idle():
            self.emit('idle')
            yield

        @contextmanager
        def writer(root):
            assert root == self.app.root
            self.emit('writer')
            yield

        def unpack(package, stage, policy, *, cancelled):
            assert policy is self.policy
            write_program(stage, chr(64 + package.release.build))
            self.emit('unpack')

        def backup(app, destination, *, cancelled):
            assert app is self.app
            destination.mkdir()
            shutil.copyfile(self.data, destination / self.data.name)
            self.emit('backup')
            return digest(self.data.read_bytes())

        def admit(package):
            assert type(package) is SimpleNamespace
            self.emit('admit')
            return package

        for module in (installation, managed_installation):
            monkeypatch.setattr(module, 'unpack', unpack)
            monkeypatch.setattr(module, 'require_verified_package', admit)
        monkeypatch.setattr(library_backup, 'create_backup', backup)
        monkeypatch.setattr(writer_guard, 'exclusive_writer', writer)
        self.transaction = cls(self.app, self.root, tmp_path / 'work', self.policy,
                               self.anchor, self.adapter, idle_lease=idle, clock=lambda: 1200)
        original_write = self.transaction._write

        def write(record, phase):
            original_write(record, phase)
            self.emit('phase:' + phase)

        monkeypatch.setattr(self.transaction, '_write', write)
        self.release = Release('resonance', 'stable', '2.0', 2, 'b'*40, 1,
                               'windows/b.zip', 512, digest(b'archive-B'), 'fixture')

    def emit(self, event):
        self.events.append(event)
        if event == self.stop_at:
            self.stop = True
        if self.effect is not None:
            self.effect(event)

    def apply(self, release=None):
        return self.transaction.apply(SimpleNamespace(release=release or self.release),
                                      cancelled=lambda: self.stop)

    def assert_a(self):
        assert self.anchor.value == self.initial
        assert (self.installed / 'version.txt').read_text() == 'A'
        assert self.data.read_bytes() == b'owner research untouched'

    def assert_b(self):
        assert self.anchor.value.sequence == 2
        assert self.anchor.value.digest == self.release.sha256
        assert (self.installed / 'version.txt').read_text() == 'B'
        assert self.data.read_bytes() == b'owner research untouched'


@pytest.mark.parametrize('point,forbidden', [
    ('entry', 'admit'), ('idle', 'unpack'), ('verify:A', 'unpack'),
    ('unpack', 'verify:B'), ('writer', 'phase:old-moved'),
    ('phase:prepared', 'phase:old-moved'), ('phase:old-moved', 'phase:new-active'),
    ('phase:new-active', 'activate'), ('activate', 'health'), ('health', 'anchor-guard'),
    ('phase:health-checked', 'anchor-guard'), ('anchor-guard', 'anchor-committed'),
])
def test_portable_cancellation_at_commit_boundaries(tmp_path, monkeypatch, point, forbidden):
    s = Scenario(tmp_path, monkeypatch, 'portable')
    s.stop_at = point
    s.stop = point == 'entry'
    with pytest.raises(UpdateCancelled):
        s.apply()
    s.assert_a()
    assert forbidden not in s.events
    if s.transaction.journal.exists():
        assert read_record(s.transaction)['phase'] == 'rolled-back'


@pytest.mark.parametrize('point,forbidden', [
    ('entry', 'admit'), ('idle', 'unpack'), ('verify:A', 'unpack'),
    ('unpack', 'capture'), ('phase:prepared', 'phase:activating'),
    ('writer', 'activate'), ('phase:activating', 'activate'),
    ('health', 'anchor-guard'), ('phase:health-checked', 'anchor-guard'),
    ('anchor-guard', 'anchor-committed'),
])
def test_managed_cancellation_at_commit_boundaries(tmp_path, monkeypatch, point, forbidden):
    s = Scenario(tmp_path, monkeypatch, 'managed')
    s.stop_at = point
    s.stop = point == 'entry'
    with pytest.raises(UpdateCancelled):
        s.apply()
    s.assert_a()
    assert forbidden not in s.events
    if s.transaction.journal.exists():
        assert read_record(s.transaction)['phase'] == 'rolled-back'


@pytest.mark.parametrize('kind', ['portable', 'managed'])
def test_cancellation_after_protected_commit_does_not_restore_A(tmp_path, monkeypatch, kind):
    s = Scenario(tmp_path, monkeypatch, kind)
    s.stop_at = 'anchor-committed'
    result = s.apply()
    s.assert_b()
    assert result['status'] == 'complete'
    assert s.anchor.commits == 1
    assert s.transaction.recover() == 'complete'
    assert s.anchor.commits == 1 and s.adapter.activated == 1


@pytest.mark.parametrize('kind', ['portable', 'managed'])
@pytest.mark.parametrize('phase', ['complete', 'rolled-back'])
def test_terminal_journal_disagrees_with_protected_store(tmp_path, monkeypatch, kind, phase):
    s = Scenario(tmp_path, monkeypatch, kind)
    s.apply()
    record = read_record(s.transaction)
    record['phase'] = phase
    if phase == 'complete':
        s.anchor.value = s.initial
    s.transaction.journal.write_bytes(json_bytes(record))
    with pytest.raises(TrustError, match='protected state'):
        s.transaction.recover()
    assert s.adapter.activated == 1 and s.data.read_bytes() == b'owner research untouched'


@pytest.mark.parametrize('kind', ['portable', 'managed'])
def test_misleading_terminal_record_does_not_admit_new_update(tmp_path, monkeypatch, kind):
    s = Scenario(tmp_path, monkeypatch, kind)
    s.apply()
    record = read_record(s.transaction)
    record['phase'] = 'rolled-back'
    s.transaction.journal.write_bytes(json_bytes(record))
    later = replace(s.release, build=3, version='3.0', sha256=digest(b'archive-C'))
    before = len(s.events)
    with pytest.raises(TrustError, match='protected state'):
        s.apply(later)
    assert 'unpack' not in s.events[before:]
    assert s.adapter.activated == 1


@pytest.mark.parametrize('kind', ['portable', 'managed'])
def test_pending_protected_commit_is_recovered_without_second_activation(tmp_path, monkeypatch, kind):
    s = Scenario(tmp_path, monkeypatch, kind)
    def fail(event):
        if event == 'anchor-committed':
            raise OSError('fixture: crash after protected commit')
    s.effect = fail
    with pytest.raises(OSError, match='after protected commit'):
        s.apply()
    s.assert_b()
    s.effect = None
    assert s.transaction.recover() == 'complete'
    assert s.transaction.recover() == 'complete'
    assert s.adapter.activated == 1 and s.anchor.commits == 1


@pytest.mark.parametrize('route', ['apply', 'recover'])
@pytest.mark.parametrize('effect,message', [
    ('payload', 'payload changed'),
    ('resealed', 'terminal update identity'),
    ('proof', 'captured managed update identity changed'),
    ('anchor', 'Protected update state changed after managed completion'),
    ('anchor-during-verification', 'Protected update state changed after managed completion'),
])
def test_managed_refuses_changed_completion_authority(tmp_path, monkeypatch, route, effect, message):
    s = Scenario(tmp_path, monkeypatch, 'managed')
    original_journal = None
    if route == 'recover':
        def crash(event):
            if event == 'anchor-committed':
                raise OSError('fixture: committed before managed completion')
        s.effect = crash
        with pytest.raises(OSError, match='committed before managed completion'):
            s.apply()
        original_journal = s.transaction.journal.read_bytes()
        assert read_record(s.transaction)['phase'] == 'health-checked'

    changed_anchor = Anchor(3, digest(b'archive-C'), 1200)
    finish_seen = False

    def mutate(event):
        nonlocal finish_seen
        if event == 'finish-upgrade':
            finish_seen = True
            if effect == 'payload':
                (s.installed / 'version.txt').write_bytes(b'X')
            elif effect == 'resealed':
                new = write_program(s.installed, 'X')
                path = s.root / 'marker.json'
                marker = json.loads(path.read_bytes())
                marker['bundle_sha256'] = new
                path.write_bytes(json_bytes(marker))
            elif effect == 'proof':
                _, previous, _ = s.transaction._paths(read_record(s.transaction))
                path = previous / proof_protocol.PROOF_FILE
                path.write_bytes(path.read_bytes() + b' ')
            elif effect == 'anchor':
                s.anchor.value = changed_anchor
        elif event == 'verify:B' and finish_seen and effect == 'anchor-during-verification':
            s.anchor.value = changed_anchor

    s.effect = mutate
    operation = s.apply if route == 'apply' else s.transaction.recover
    error = ValueError if effect == 'proof' else TrustError
    with pytest.raises(error, match=message):
        operation()

    assert finish_seen
    record = read_record(s.transaction)
    assert record['phase'] == 'health-checked'
    if original_journal is not None:
        assert s.transaction.journal.read_bytes() == original_journal
    _, previous, _ = s.transaction._paths(record)
    assert (previous / 'app' / 'version.txt').read_bytes() == b'A'
    assert s.data.read_bytes() == b'owner research untouched'
    assert (s.transaction.work / record['backup'] / s.data.name).read_bytes() == s.data.read_bytes()
    assert s.adapter.activated == 1 and s.anchor.commits == 1
    assert 'restore' not in s.events
    if effect in ('anchor', 'anchor-during-verification'):
        assert s.anchor.value == changed_anchor
    else:
        assert s.anchor.value.sequence == 2 and s.anchor.value.digest == s.release.sha256


@pytest.mark.parametrize('kind', ['portable', 'managed'])
def test_valid_two_sequential_updates_keep_research(tmp_path, monkeypatch, kind):
    s = Scenario(tmp_path, monkeypatch, kind)
    s.apply()
    later = replace(s.release, build=3, version='3.0', sha256=digest(b'archive-C'))
    assert s.apply(later)['status'] == 'complete'
    assert s.anchor.commits == 2 and s.adapter.activated == 2
    assert (s.installed / 'version.txt').read_text() == 'C'
    assert s.data.read_bytes() == b'owner research untouched'
    assert s.transaction.recover() == 'complete'


@pytest.mark.parametrize('effect,message', [
    ('payload', 'payload changed'),
    ('manifest', 'manifest changed'),
    ('resealed', 'manifest changed'),
    ('anchor', 'Protected update state changed after portable commit'),
    ('anchor-reset', 'Protected update state changed after portable commit'),
    ('anchor-during-verification', 'Protected update state changed after portable commit'),
    ('clock-regressed', 'Protected update state changed after portable commit'),
])
def test_portable_apply_rechecks_authority_after_commit(tmp_path, monkeypatch, effect, message):
    s = Scenario(tmp_path, monkeypatch, 'portable')
    committed = None
    original_journal = None
    changed = Anchor(3, digest(b'archive-C'), 1200)

    def mutate(event):
        nonlocal committed, original_journal
        if event == 'anchor-committed':
            committed = s.anchor.value
            original_journal = s.transaction.journal.read_bytes()
            if effect == 'payload':
                (s.installed / 'version.txt').write_bytes(b'X')
            elif effect == 'manifest':
                path = s.installed / 'bundle-manifest.json'
                path.write_bytes(path.read_bytes() + b'\n')
            elif effect == 'resealed':
                write_program(s.installed, 'X')
            elif effect == 'anchor':
                s.anchor.value = changed
            elif effect == 'anchor-reset':
                s.anchor.value = s.initial
            elif effect == 'clock-regressed':
                s.anchor.value = replace(committed, max_utc=committed.max_utc - 1)
        elif event == 'verify:B' and committed is not None and effect == 'anchor-during-verification':
            s.anchor.value = changed

    s.effect = mutate
    with pytest.raises(TrustError, match=message):
        s.apply()

    assert committed is not None
    record = read_record(s.transaction)
    assert record['phase'] == 'health-checked'
    assert s.transaction.journal.read_bytes() == original_journal
    _, previous, failed = s.transaction._paths(record)
    assert (previous / 'version.txt').read_bytes() == b'A'
    assert not failed.exists()
    assert s.data.read_bytes() == b'owner research untouched'
    assert (s.transaction.work / record['backup'] / s.data.name).read_bytes() == s.data.read_bytes()
    assert s.adapter.activated == 1 and s.anchor.commits == 1
    expected = (s.initial if effect == 'anchor-reset' else
                changed if effect in ('anchor', 'anchor-during-verification') else
                replace(committed, max_utc=committed.max_utc - 1) if effect == 'clock-regressed' else
                committed)
    assert s.anchor.value == expected


@pytest.mark.parametrize('location', ['prior-after-backup', 'stage-after-backup', 'stage-after-rename', 'new-after-health'])
def test_self_consistent_reseal_cannot_change_captured_manifest(tmp_path, monkeypatch, location):
    s = Scenario(tmp_path, monkeypatch, 'portable')
    def mutate(event):
        if location == 'prior-after-backup' and event == 'backup':
            write_program(s.installed, 'X')
        elif location == 'stage-after-backup' and event == 'backup':
            stage, = s.transaction.work.glob('stage-*')
            write_program(stage, 'X')
        elif location == 'stage-after-rename' and event == 'phase:new-active':
            write_program(s.installed, 'X')
        elif location == 'new-after-health' and event == 'health':
            # Keep version label B, change manifest bytes without changing the
            # payload (valid JSON and same semantics, different exact digest).
            p = s.installed / 'bundle-manifest.json'
            p.write_bytes(p.read_bytes()+b'\n')
    s.effect = mutate
    with pytest.raises(TrustError, match='manifest changed'):
        s.apply()
    assert s.anchor.value == s.initial and s.anchor.commits == 0
    assert s.data.read_bytes() == b'owner research untouched'
    if location != 'prior-after-backup':
        assert (s.installed / 'version.txt').read_text() == 'A'


def test_rollback_refuses_resealed_previous_before_moving_B(tmp_path, monkeypatch):
    s = Scenario(tmp_path, monkeypatch, 'portable')
    class Interrupted(BaseException):
        pass
    def crash(event):
        if event == 'phase:new-active':
            raise Interrupted()
    s.effect = crash
    with pytest.raises(Interrupted):
        s.apply()
    s.effect = None
    record = read_record(s.transaction)
    previous = s.installed.parent / record['previous']
    write_program(previous, 'X')
    with pytest.raises(TrustError, match='previous bundle manifest changed'):
        s.transaction.recover()
    assert (s.installed / 'version.txt').read_text() == 'B'
    assert (previous / 'version.txt').read_text() == 'X'
    assert s.anchor.value == s.initial


@pytest.mark.parametrize('kind', ['portable', 'managed'])
def test_terminal_receipt_refuses_different_valid_program(tmp_path, monkeypatch, kind):
    s = Scenario(tmp_path, monkeypatch, kind)
    s.apply()
    new = write_program(s.installed, 'X')
    if kind == 'managed':
        marker_path = s.root / 'marker.json'
        marker = json.loads(marker_path.read_bytes())
        marker['bundle_sha256'] = new
        marker_path.write_bytes(json_bytes(marker))
    with pytest.raises(TrustError, match='manifest changed|terminal update identity'):
        s.transaction.recover()
    assert s.adapter.activated == 1
    assert s.anchor.value.sequence == 2


def test_committed_pending_receipt_refuses_changed_candidate_before_health(tmp_path, monkeypatch):
    s = Scenario(tmp_path, monkeypatch, 'portable')
    def crash(event):
        if event == 'anchor-committed':
            raise OSError('committed fixture')
    s.effect = crash
    with pytest.raises(OSError, match='committed fixture'):
        s.apply()
    s.effect = None
    write_program(s.installed, 'X')
    before = s.adapter.checked
    with pytest.raises(TrustError, match='manifest changed'):
        s.transaction.recover()
    assert s.adapter.checked == before
    assert s.anchor.value.sequence == 2


@pytest.mark.parametrize('field,value', [('candidate_manifest_sha256', True), ('previous_manifest_sha256', 'f'*63),
                                         ('candidate_manifest_sha256', None)])
def test_v2_journal_rejects_malformed_manifest_identity(tmp_path, monkeypatch, field, value):
    s = Scenario(tmp_path, monkeypatch, 'portable')
    s.apply()
    record = read_record(s.transaction)
    assert record['version'] == 2
    record[field] = value
    s.transaction.journal.write_bytes(json_bytes(record))
    with pytest.raises(TrustError, match='captured bundle manifest digest'):
        s.transaction.recover()


def test_legacy_journal_remains_readable_without_new_identity_claim(tmp_path, monkeypatch):
    s = Scenario(tmp_path, monkeypatch, 'portable')
    s.apply()
    record = read_record(s.transaction)
    record['version'] = 1
    record.pop('candidate_manifest_sha256', None)
    record.pop('previous_manifest_sha256', None)
    s.transaction.journal.write_bytes(json_bytes(record))
    assert s.transaction.recover() == 'complete'
    assert s.adapter.activated == 1


def test_real_adapter_admits_exact_manifest_bytes_and_returns_digest(tmp_path):
    root = tmp_path / 'program'
    expected = write_program(root, 'A')
    snapshots = []
    def verify(path, *, manifest_bytes=None):
        snapshots.append(manifest_bytes)
        verify_program(path, manifest_bytes=manifest_bytes)
    adapter = installation.WindowsBundleAdapter(verify)
    assert adapter.verify(root) == expected
    assert snapshots == [(root / 'bundle-manifest.json').read_bytes()]


def test_real_adapter_refuses_manifest_replacement_inside_verifier(tmp_path):
    root = tmp_path / 'program'
    write_program(root, 'A')
    def verify(path, *, manifest_bytes=None):
        verify_program(path, manifest_bytes=manifest_bytes)
        write_program(path, 'X')
    adapter = installation.WindowsBundleAdapter(verify)
    with pytest.raises(TrustError, match='manifest changed'):
        adapter.verify(root)


def test_legacy_adapter_without_manifest_result_remains_supported(tmp_path, monkeypatch):
    s = Scenario(tmp_path, monkeypatch, 'portable')
    original = s.adapter.verify
    def legacy(root):
        original(root)
    monkeypatch.setattr(s.adapter, 'verify', legacy)
    s.apply()
    record = read_record(s.transaction)
    assert record['version'] == 1
    assert 'previous_manifest_sha256' not in record and 'candidate_manifest_sha256' not in record
    assert s.transaction.recover() == 'complete'
    s.assert_b()


@pytest.mark.parametrize('evidence', ['stage', 'failed', 'previous'])
def test_internal_legacy_rollback_contract_remains_compatible(tmp_path, evidence):
    # The #336 isolated rollback tests supply only a phase; external journal
    # reads still require an exact versioned schema in _record().
    tx = object.__new__(installation.UpdateTransaction)
    tx.installed = tmp_path / 'installed'
    tx.adapter = PortableAdapter(lambda event: None)
    stage, previous, failed = (tmp_path / name for name in ('stage', 'previous', 'failed'))
    tx._paths = lambda record: (stage, previous, failed)
    tx._write = lambda record, phase: record.update(phase=phase)
    record = {'phase': 'prepared' if evidence == 'stage' else 'new-active'}
    if evidence == 'previous':
        write_program(previous, 'A')
        write_program(tx.installed, 'B')
    else:
        write_program(tx.installed, 'A')
        (stage if evidence == 'stage' else failed).mkdir()
    tx._rollback(record)
    assert record['phase'] == 'rolled-back'
    assert (tx.installed / 'version.txt').read_text() == 'A'


@pytest.mark.parametrize('effect,message', [
    ('manifest', 'manifest changed'),
    ('payload', 'payload changed'),
    ('anchor', 'Protected update state changed'),
    ('anchor-after-verify', 'Protected update state changed'),
])
def test_committed_recovery_rechecks_authority_after_health(tmp_path, monkeypatch, effect, message):
    s = Scenario(tmp_path, monkeypatch, 'portable')

    def crash(event):
        if event == 'anchor-committed':
            raise OSError('fixture: committed before final journal')

    s.effect = crash
    with pytest.raises(OSError, match='committed before final journal'):
        s.apply()
    record = read_record(s.transaction)
    assert record['phase'] == 'health-checked'
    previous = s.installed.parent / record['previous']
    original_journal = s.transaction.journal.read_bytes()
    committed = s.anchor.value
    health_seen = False

    def mutate(event):
        nonlocal health_seen
        if event == 'health':
            health_seen = True
            if effect == 'manifest':
                path = s.installed / 'bundle-manifest.json'
                path.write_bytes(path.read_bytes() + b'\n')
            elif effect == 'payload':
                (s.installed / 'version.txt').write_bytes(b'X')
            elif effect == 'anchor':
                s.anchor.value = Anchor(3, digest(b'archive-C'), committed.max_utc)
        elif event == 'verify:B' and health_seen and effect == 'anchor-after-verify':
            s.anchor.value = Anchor(3, digest(b'archive-C'), committed.max_utc)

    s.effect = mutate
    # The synthetic health implementation computes the label after emitting
    # its event. Make a successful health result explicit for payload changes.
    original_health = s.adapter.health
    if effect == 'payload':
        def health(root, release):
            original_health(root, release)
            return True
        monkeypatch.setattr(s.adapter, 'health', health)

    with pytest.raises(TrustError, match=message):
        s.transaction.recover()
    assert health_seen
    assert s.transaction.journal.read_bytes() == original_journal
    assert (previous / 'version.txt').read_text() == 'A'
    assert s.data.read_bytes() == b'owner research untouched'
    assert s.adapter.activated == 1 and s.anchor.commits == 1
    assert s.anchor.value == (committed if effect in ('manifest', 'payload')
                              else Anchor(3, digest(b'archive-C'), committed.max_utc))

