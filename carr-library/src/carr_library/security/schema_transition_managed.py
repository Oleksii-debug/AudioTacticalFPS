"""Paired managed program/data transaction for the fixed genuine-V5 bridge.

Normal v1 update admission is unchanged. This route freshly authenticates a
separately signed 5-to6 plan while retaining actual installation/data owners.
Only B's separate staged data copy is migrated. A rechecks it after the owned
child exits, publishes one database file, and commits the protected anchor
before the normal managed marker admits applications.

Recovery never constructs LibraryApp. Before commit it restores exact retained
V5 database bytes before A's program/wrapper; after commit it preserves current
V6 edits and can only complete B. Source fixtures are not native installation
qualification.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import re
import sqlite3
import time
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..application import LibraryApp
from ..backup_capacity import capacity
from ..ingest.writer_guard import writer_lease
from ..storage.schema_identity import schema_fingerprint
from ._files import (
    TrustError, directory, file_info, json_bytes, json_value, locked,
    read_bytes, snapshot_reader, sync_directory)
from .anchors import Anchor
from .installation import unpack
from .managed_installation import (
    MAX_UNINSTALL_FILE, UNINSTALL_FILES, WindowsManagedSetupAdapter, setup_receipt)
from .schema_transition import (
    LocalSchemaTransitionReviewer, SchemaTransitionReview, SOURCE_FINGERPRINT, DESTINATION_FINGERPRINT,
    _database_identity, _observe_library, _require_bridge)
from .schema_transition_data import _publish_record, _record_failure, prepare_transition_data
from .schema_transition_package import download_transition_package
from .schema_transition_pairing import create_pairing
from .schema_transition_records import _hash, _inputs, _object, _separate
from .schema_transition_snapshot import (
    catalog_snapshot, file_snapshot, payload_snapshot)
from .updates import Release, _cancel


JOURNAL = 'schema-activation.json'
HEALTH = 'health-v6.json'
_PHASES = {
    'prepared': {'activating', 'rolled-back'},
    'activating': {'health-checked', 'rolled-back'},
    'health-checked': {'publishing-data', 'rolled-back'},
    'publishing-data': {'data-published', 'rolled-back'},
    'data-published': {'committed', 'rolled-back'},
    'committed': {'complete'},
    'complete': set(), 'rolled-back': set(),
}


def _sha(raw):
    return sha256(raw).hexdigest()


def _sync(*directories):
    first = None
    for path in directories:
        try:
            sync_directory(path)
        except BaseException as error:
            if first is None:
                first = error
            else:
                first.add_note('Additional directory sync failed: ' + repr(error))
    if first is not None:
        raise first


def _copy_database(source, target, expected, check, *, capacity_profile=None):
    """Create only a new exact copy; interrupted or foreign targets stay kept."""
    maximum = capacity(capacity_profile)['database']
    if type(expected['bytes']) is not int or not 0 < expected['bytes'] <= maximum:
        raise TrustError('The retained database exceeds the selected capacity profile.')
    if os.path.lexists(target):
        if file_snapshot(target, maximum, check) != expected:
            raise TrustError('A retained database copy has unexpected bytes; keep it for review.')
        # A previous interrupted attempt may have completed bytes but failed
        # durability. Re-establish it before reusing that exact retained copy.
        stream, failure = target.open('r+b'), None
        try:
            os.fsync(stream.fileno())
        except BaseException as error:
            failure = error
        try:
            stream.close()
        except BaseException as error:
            failure = _record_failure(failure, 'closing a retained database copy', error)
        try:
            sync_directory(target.parent)
        except BaseException as error:
            failure = _record_failure(failure, 'syncing a retained database copy', error)
        if failure is not None:
            raise failure
        if file_snapshot(target, maximum, check) != expected:
            raise TrustError('A retained database copy changed during durability checking.')
        return
    before = file_info(source)
    if before.st_size != expected['bytes']:
        raise TrustError('The source database size changed before copying.')
    checksum, count = sha256(), 0
    context = snapshot_reader(source, before)
    incoming = output = None
    primary, created = None, False
    try:
        incoming = context.__enter__()
        output = target.open('xb')
        created = True
        while block := incoming.read(min(1024 * 1024, before.st_size + 1 - count)):
            check()
            count += len(block)
            if count > before.st_size or output.write(block) != len(block):
                raise TrustError('The database changed or could not be copied completely.')
            checksum.update(block)
        if count != before.st_size or checksum.hexdigest() != expected['sha256']:
            raise TrustError('The database changed while copying retained bytes.')
        output.flush()
        os.fsync(output.fileno())
    except BaseException as error:
        primary = error
    if output is not None:
        try:
            output.close()
        except BaseException as error:
            primary = _record_failure(primary, 'closing the database copy', error)
    if incoming is not None:
        try:
            # Finish the source identity check and close its owned handle even
            # when writing or closing the destination already failed.
            context.__exit__(None, None, None)
        except BaseException as error:
            primary = _record_failure(primary, 'closing the database source', error)
    if created:
        try:
            sync_directory(target.parent)
        except BaseException as error:
            primary = _record_failure(primary, 'syncing the database-copy directory', error)
    if primary is not None:
        raise primary
    if file_snapshot(target, maximum, check) != expected:
        raise TrustError('The completed database copy changed.')


def _image(snapshot):
    return {key: snapshot[key] for key in ('bytes', 'sha256')}



def _live_image(root, check, *, capacity_profile=None):
    """Observe the closed live main file only while preserving any sidecars."""
    before = _database_identity(root, capacity_profile=capacity_profile)
    result = file_snapshot(root / 'library.sqlite', capacity(capacity_profile)['database'], check)
    if _database_identity(root, capacity_profile=capacity_profile) != before:
        raise TrustError('The live catalog changed during its closed-file observation.')
    return result


def _namespace(inputs):
    return {key: list(value) for key, value in inputs['namespace'].items()}


def _catalog_value(value, version, *, capacity_profile=None):
    _object(value, ('schema', 'fingerprint', 'bytes', 'sha256', 'legacy_sha256',
                    'legacy_rows'), 'catalog observation')
    if (type(value['schema']) is not int or value['schema'] != version
            or value['fingerprint'] != {5: SOURCE_FINGERPRINT, 6: DESTINATION_FINGERPRINT}[version]
            or type(value['bytes']) is not int or not 100 <= value['bytes'] <= capacity(capacity_profile)['database']
            or type(value['legacy_rows']) is not list or len(value['legacy_rows']) > 1024):
        raise TrustError('Invalid canonical catalog observation.')
    _hash(value['sha256'])
    _hash(value['legacy_sha256'])
    seen = set()
    for item in value['legacy_rows']:
        if (type(item) is not list or len(item) != 2 or type(item[0]) is not str
                or not item[0] or item[0] in seen or type(item[1]) is not int or item[1] < 0):
            raise TrustError('Invalid complete original-table projection.')
        seen.add(item[0])
    return value


def _payload_value(value):
    _object(value, ('sha256', 'files', 'directories', 'bytes'), 'retained data payload')
    _hash(value['sha256'])
    if any(type(value[key]) is not int or value[key] < 0 for key in
           ('files', 'directories', 'bytes')):
        raise TrustError('Invalid data payload observation.')
    return value


def _release(inputs):
    binding = inputs['pairing']['binding']
    app = binding['application']
    return Release(binding['product'], binding['channel'], app['version'], app['build'],
        app['source_commit'], 6, app['target'], app['length'], app['sha256'], app['notes'])


class WindowsStagedHealthRunner:
    """Invoke only installed B's fixed helper, waiting for its entire family."""
    def __init__(self, timeout=300):
        if type(timeout) is not int or not 1 <= timeout <= 1800:
            raise TrustError('Use a bounded staged health timeout.')
        self.timeout = timeout

    def run(self, adapter, program, pairing, pairing_sha256, owner, cancelled):
        if os.name != 'nt':
            raise TrustError('Installed B staged health requires actual Windows.')
        pid, handle = owner.windows_owner()
        python = program / 'app' / '.venv' / 'Scripts' / 'python.exe'
        file_info(python)
        _cancel(cancelled)
        command = [python, '-I', '-B', '-X', 'utf8', '-m',
            'carr_library.security.schema_transition_health',
            '--program-root', str(program), '--pairing', str(pairing),
            '--pairing-sha256', pairing_sha256, '--lease-pid', str(pid),
            '--lease-handle', str(handle), '--timeout', str(self.timeout)]
        code = adapter.bundle._run_owned(command, root=program / 'app',
                                         timeout=self.timeout + 30)
        if code:
            raise TrustError('Installed B did not complete the fixed staged-data health helper.')
        _cancel(cancelled)


class ManagedSchemaTransition:
    """One fresh signed bridge transition in one explicit recovery workspace."""
    def __init__(self, data_root, installed, work, reviewer, anchor, adapter, *,
                 idle_lease, health_runner=None, clock=time.time):
        if (type(reviewer) is not LocalSchemaTransitionReviewer
                or not isinstance(adapter, WindowsManagedSetupAdapter)):
            raise TrustError('Use the fixed bridge reviewer and managed setup adapter.')
        _require_bridge(reviewer.policy, reviewer.bridge_source_commit)
        self.data, self.root = directory(data_root), directory(installed)
        self.work = directory(work, create=True)
        _separate(self.data, self.root, self.work)
        if (self.work.stat().st_dev != self.root.parent.stat().st_dev
                or self.root.stat().st_dev != self.root.parent.stat().st_dev):
            raise TrustError('Program recovery must share the managed program filesystem.')
        self.reviewer, self.policy = reviewer, reviewer.policy
        capacity(reviewer.capacity_profile)
        self.capacity_profile = reviewer.capacity_profile
        self.anchor, self.adapter = anchor, adapter
        self.idle_lease, self.clock = idle_lease, clock
        self.health_runner = WindowsStagedHealthRunner() if health_runner is None else health_runner
        self.journal = self.work / JOURNAL

    def _binding(self, inputs):
        binding = inputs['pairing']['binding']
        if ((binding['product'], binding['channel'], binding['bridge_build'],
             binding['bridge_source_commit']) !=
            (self.policy.product, self.policy.channel, self.policy.current_build,
             self.reviewer.bridge_source_commit)
                or binding['capacity_profile'] != self.capacity_profile
                or inputs['live'] != self.data or inputs['update_work'] != self.work):
            raise TrustError('The paired transition belongs to another bridge or library.')

    def _start(self, pairing, before, check):
        inputs = _inputs(self.root, pairing.path, pairing.sha256)
        self._binding(inputs)
        staged = catalog_snapshot(inputs['staged_root'], 5, check, capacity_profile=self.capacity_profile)
        if _image(staged) != dict(bytes=inputs['prepared']['staged']['database_bytes'],
                                 sha256=inputs['prepared']['staged']['database_sha256']):
            raise TrustError('The prepared V5 stage changed before journaling.')
        record = dict(schema=1, kind='carr-managed-schema-transition-journal',
            transaction=inputs['pairing']['transaction'], program_root=str(self.root),
            live_root=str(self.data), update_work=str(self.work), pairing_sha256=pairing.sha256,
            before=json_value(before.encode()), namespace=_namespace(inputs),
            staged_v5=staged, preserved_payload=payload_snapshot(inputs['staged_root'], check,
                capacity_profile=self.capacity_profile),
            live_payload=payload_snapshot(self.data, check, capacity_profile=self.capacity_profile))
        digest = _publish_record(self.work, JOURNAL, record)
        return dict(record=record, inputs=inputs, before=before, phase='prepared',
                    sequence=0, last_sha256=digest, output=None, health_sha256=None)

    def _event(self, state, phase, *, output=None, health_sha256=None):
        if phase not in _PHASES[state['phase']]:
            raise TrustError('Invalid paired transition journal step.')
        if output is not None:
            _catalog_value(output, 6, capacity_profile=self.capacity_profile)
        output = state['output'] if output is None else output
        health_sha256 = state['health_sha256'] if health_sha256 is None else health_sha256
        value = dict(schema=1, kind='carr-managed-schema-transition-step',
            transaction=state['record']['transaction'], sequence=state['sequence'] + 1,
            previous_sha256=state['last_sha256'], phase=phase,
            output=output, health_sha256=health_sha256)
        digest = _publish_record(state['inputs']['work'],
                                'phase-' + str(value['sequence']).zfill(4) + '.json', value)
        state.update(phase=phase, sequence=value['sequence'], last_sha256=digest,
                     output=output, health_sha256=health_sha256)

    def _load(self):
        raw = read_bytes(self.journal, 16 * 1024)
        record = _object(json_value(raw, maximum=16 * 1024),
            ('schema', 'kind', 'transaction', 'program_root', 'live_root', 'update_work',
             'pairing_sha256', 'before', 'namespace', 'staged_v5',
             'preserved_payload', 'live_payload'), 'paired transition journal')
        if (type(record['schema']) is not int or record['schema'] != 1
                or record['kind'] != 'carr-managed-schema-transition-journal'
                or type(record['transaction']) is not str
                or not re.fullmatch('[0-9a-f]{32}', record['transaction'])
                or (record['program_root'], record['live_root'], record['update_work']) !=
                   (str(self.root), str(self.data), str(self.work))):
            raise TrustError('Unsupported or retargeted paired transition journal.')
        _catalog_value(record['staged_v5'], 5, capacity_profile=self.capacity_profile)
        _payload_value(record['preserved_payload'])
        _payload_value(record['live_payload'])
        work = self.data.parent / ('.resonance-schema-' + record['transaction'])
        inputs = _inputs(self.root, work / 'pairing.json', _hash(record['pairing_sha256']))
        self._binding(inputs)
        if record['namespace'] != _namespace(inputs):
            raise TrustError('A paired transaction directory changed identity.')
        before = Anchor.decode(json_bytes(record['before']))
        release = _release(inputs)
        if release.build <= max(before.sequence, self.policy.current_build):
            raise TrustError('Protected recovery identity does not advance this bridge.')
        state = dict(record=record, inputs=inputs, before=before, phase='prepared',
                     sequence=0, last_sha256=_sha(raw), output=None, health_sha256=None)
        paths = sorted(path for path in work.iterdir() if path.name.startswith('phase-'))
        if len(paths) > 8:
            raise TrustError('Excess paired recovery steps.')
        for path in paths:
            expected = 'phase-' + str(state['sequence'] + 1).zfill(4) + '.json'
            if path.name != expected:
                raise TrustError('Missing or unexpected paired recovery step.')
            raw = read_bytes(path, 16 * 1024)
            value = _object(json_value(raw, maximum=16 * 1024),
                ('schema', 'kind', 'transaction', 'sequence', 'previous_sha256',
                 'phase', 'output', 'health_sha256'), 'paired transition step')
            if (type(value['schema']) is not int or value['schema'] != 1
                    or value['kind'] != 'carr-managed-schema-transition-step'
                    or value['transaction'] != record['transaction']
                    or type(value['sequence']) is not int or value['sequence'] != state['sequence'] + 1
                    or value['previous_sha256'] != state['last_sha256']
                    or value['phase'] not in _PHASES[state['phase']]):
                raise TrustError('Invalid paired recovery history.')
            if value['output'] is not None:
                _catalog_value(value['output'], 6, capacity_profile=self.capacity_profile)
                _hash(value['health_sha256'])
            elif value['health_sha256'] is not None:
                raise TrustError('Health identity lacks its validated staged catalog.')
            if state['output'] is not None and (value['output'], value['health_sha256']) != (
                    state['output'], state['health_sha256']):
                raise TrustError('A recovery step replaced the staged health identity.')
            if value['phase'] in ('health-checked', 'publishing-data', 'data-published', 'committed', 'complete') and value['output'] is None:
                raise TrustError('The recovery step has no staged health observation.')
            state.update(phase=value['phase'], sequence=value['sequence'],
                         last_sha256=_sha(raw), output=value['output'],
                         health_sha256=value['health_sha256'])
        return state

    def _unchanged_inputs(self, state, writer, installation):
        inputs = _inputs(self.root, state['inputs']['work'] / 'pairing.json',
                         state['record']['pairing_sha256'])
        if inputs != state['inputs'] or _namespace(inputs) != state['record']['namespace']:
            raise TrustError('Paired inputs changed while the transaction owned them.')
        writer.check(self.data)
        installation.check(self.root, True)

    def _health(self, state, check):
        inputs = state['inputs']
        raw = read_bytes(inputs['work'] / HEALTH, 16 * 1024)
        health = _object(json_value(raw, maximum=16 * 1024),
            ('schema', 'kind', 'status', 'transaction', 'program_root', 'staged_directory',
             'pairing_sha256', 'prepared_sha256', 'intent_sha256', 'program_proof_sha256',
             'setup_receipt_sha256', 'backup_manifest_sha256', 'plan_sha256',
             'application_sha256', 'program', 'staged', 'preserved_payload'),
            'staged schema health receipt')
        binding, pair = inputs['pairing']['binding'], inputs['pairing']
        expected = dict(schema=1, kind='carr-staged-schema-transition-health',
            status='STAGED_V6_VALIDATED', transaction=pair['transaction'],
            program_root=str(self.root), staged_directory='staged-data',
            pairing_sha256=state['record']['pairing_sha256'],
            prepared_sha256=pair['prepared']['sha256'],
            intent_sha256=inputs['prepared']['intent_sha256'],
            program_proof_sha256=pair['program_proof']['sha256'],
            setup_receipt_sha256=pair['setup_receipt']['sha256'],
            backup_manifest_sha256=inputs['prepared']['backup']['manifest_sha256'],
            plan_sha256=binding['plan_sha256'], application_sha256=binding['application']['sha256'])
        if type(health['schema']) is not int or any(health[key] != value for key, value in expected.items()):
            raise TrustError('B health is not bound to the exact program/data transaction.')
        after = catalog_snapshot(inputs['staged_root'], 6, check, capacity_profile=self.capacity_profile)
        before = state['record']['staged_v5']
        payload = payload_snapshot(inputs['staged_root'], check,
                capacity_profile=self.capacity_profile)
        if (health['staged'] != after or health['preserved_payload'] != payload
                or payload != state['record']['preserved_payload']
                or (after['legacy_sha256'], after['legacy_rows']) !=
                   (before['legacy_sha256'], before['legacy_rows'])):
            raise TrustError('B changed existing rows, source assets or private sidecars.')
        identity = _object(health['program'], ('source_commit', 'version', 'bundle_sha256',
            'setup_sha256', 'owner_sha256', 'inventory_sha256', 'helper_sha256',
            'interpreter_sha256'), 'installed B health identity')
        receipt = setup_receipt(inputs['stage'], _release(inputs))
        owned = self.adapter.maintenance.owned(self.root, receipt['bundle_manifest_sha256'],
                                                receipt['setup_sha256'], allow_updating=True)
        inventory = self.adapter.maintenance.inventory(self.root / 'app')
        helper = self.root / 'app/.venv/Lib/site-packages/carr_library/security/schema_transition_health.py'
        python = self.root / 'app/.venv/Scripts/python.exe'
        expected_program = dict(source_commit=binding['application']['source_commit'],
            version=binding['application']['version'], bundle_sha256=receipt['bundle_manifest_sha256'],
            setup_sha256=receipt['setup_sha256'],
            owner_sha256=self.adapter.maintenance.marker(self.root)['owner_sha256'],
            inventory_sha256=_sha(json_bytes(inventory)),
            helper_sha256=file_snapshot(helper, 32 * 1024**2, check)['sha256'],
            interpreter_sha256=file_snapshot(python, 1024**3, check)['sha256'])
        if identity != expected_program or inventory != (owned['files'], owned['directories']):
            raise TrustError('B health does not identify the actual installed owned program.')
        return after, _sha(raw)

    def _publish_data(self, state, writer, installation, check):
        inputs, old = state['inputs'], state['inputs']['intent']['source_database']
        original = dict(bytes=old['bytes'], sha256=old['sha256'])
        self._unchanged_inputs(state, writer, installation)
        if (_live_image(self.data, check, capacity_profile=self.capacity_profile) != original
                or payload_snapshot(self.data, check, capacity_profile=self.capacity_profile) != state['record']['live_payload']):
            raise TrustError('The live V5 library changed before data publication.')
        _copy_database(self.data / 'library.sqlite', inputs['work'] / 'original-v5.sqlite',
                       original, check, capacity_profile=self.capacity_profile)
        candidate = inputs['work'] / 'publish-v6.sqlite'
        _copy_database(inputs['staged_root'] / 'library.sqlite', candidate,
                       _image(state['output']), check, capacity_profile=self.capacity_profile)
        self._event(state, 'publishing-data')
        self._unchanged_inputs(state, writer, installation)
        check()
        if _live_image(self.data, check, capacity_profile=self.capacity_profile) != original:
            raise TrustError('The live V5 catalog changed before its atomic replacement.')
        os.replace(candidate, self.data / 'library.sqlite')
        _sync(self.data, inputs['work'])
        if catalog_snapshot(self.data, 6, check, capacity_profile=self.capacity_profile) != state['output']:
            raise TrustError('The published database differs from the validated staged copy.')
        self._event(state, 'data-published')

    def _restore_data(self, state, writer, installation):
        # No cancellation here: retain ownership until safe rollback completes.
        check = lambda: None
        self._unchanged_inputs(state, writer, installation)
        inputs, old = state['inputs'], state['inputs']['intent']['source_database']
        original = dict(bytes=old['bytes'], sha256=old['sha256'])
        live = self.data / 'library.sqlite'
        current = _live_image(self.data, check, capacity_profile=self.capacity_profile)
        if current != original:
            if state['output'] is None or current != _image(state['output']):
                raise TrustError('Unexpected live database edits require review; no old snapshot was restored.')
            retained = inputs['work'] / 'original-v5.sqlite'
            if file_snapshot(retained, capacity(self.capacity_profile)['database'], check) != original:
                raise TrustError('The genuine original V5 bytes are unavailable or changed.')
            _copy_database(live, inputs['work'] / 'failed-v6.sqlite', current, check,
                           capacity_profile=self.capacity_profile)
            candidate = inputs['work'] / 'rollback-v5.sqlite'
            _copy_database(retained, candidate, original, check,
                           capacity_profile=self.capacity_profile)
            writer.check(self.data)
            if _live_image(self.data, check, capacity_profile=self.capacity_profile) != current:
                raise TrustError('The live database changed during rollback; retain every version.')
            os.replace(candidate, live)
        _sync(self.data, inputs['work'])
        if _live_image(self.data, check, capacity_profile=self.capacity_profile) != original:
            raise TrustError('The V5 rollback did not retain the exact original database bytes.')
        self._observe_v5(state)
        writer.check(self.data)

    def _observe_v5(self, state):
        # The approved original may be a closed WAL-format main database. Use
        # the original private-copy observer rather than changing live journal
        # mode or requiring B's staged rollback-journal representation.
        if os.path.lexists(self.data / '.restore-incomplete'):
            raise TrustError('The live V5 library has incomplete restore state.')
        with TemporaryDirectory(prefix='.recovery-v5-', dir=state['inputs']['work']) as tmp:
            return _observe_library(self.data, Path(tmp) / 'catalog.sqlite', lambda: False,
                                    capacity_profile=self.capacity_profile)

    def _observe_committed_v6(self):
        """Validate current V6 through a private copy, preserving closed WAL.

        Recovery accepts later legitimate edition/data edits. It compares no
        current row or byte with the pre-migration baseline and never opens the
        live database with SQLite or a V5 application constructor.
        """
        before = _database_identity(self.data, capacity_profile=self.capacity_profile)
        current = _live_image(self.data, lambda: None, capacity_profile=self.capacity_profile)
        with TemporaryDirectory(prefix='.committed-observation-', dir=self.data.parent) as temporary:
            copied = Path(temporary) / 'library.sqlite'
            _copy_database(self.data / 'library.sqlite', copied, current, lambda: None,
                           capacity_profile=self.capacity_profile)
            try:
                with closing(sqlite3.connect(copied.as_uri() + '?mode=ro', uri=True,
                                             isolation_level=None, timeout=0)) as db:
                    db.execute('PRAGMA query_only=ON')
                    db.execute('BEGIN')
                    if (db.execute('PRAGMA user_version').fetchone()[0] != 6
                            or schema_fingerprint(db) != DESTINATION_FINGERPRINT
                            or db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]
                            or db.execute('PRAGMA foreign_key_check').fetchone()):
                        raise TrustError('The current committed V6 catalog failed its canonical observation.')
                    db.rollback()
            except sqlite3.Error as error:
                raise TrustError('The committed V6 catalog could not be observed safely.') from error
        if (_database_identity(self.data, capacity_profile=self.capacity_profile) != before
                or _live_image(self.data, lambda: None,
                               capacity_profile=self.capacity_profile) != current):
            raise TrustError('The committed V6 catalog changed during its private-copy observation.')

    def _verify_restored_a(self, state):
        inputs = state['inputs']
        current = self.adapter.verify_current(self.root)
        if any(current[key] != value for key, value in inputs['proof']['old'].items()):
            raise TrustError('The terminal original program differs from the paired A identity.')
        bundle = self.adapter.maintenance.bundle(self.root / 'app', current['bundle_sha256'],
                                                  allow_installed=True)
        if bundle['source_commit'] != inputs['pairing']['binding']['bridge_source_commit']:
            raise TrustError('The restored program is not the original genuine bridge source.')
        wrapper = self.adapter._read_wrapper(self.root, inputs['previous'] / 'wrapper',
                                              inputs['pairing']['wrapper_sha256'])
        if self.adapter.registration.snapshot(self.root) != wrapper['registration']:
            raise TrustError('The restored A registration or shortcuts changed.')
        for name in UNINSTALL_FILES:
            expected = wrapper['files'][name]
            path = self.root / name
            if expected is None:
                if os.path.lexists(path):
                    raise TrustError('An unexpected original uninstaller file appeared.')
            else:
                raw = read_bytes(path, MAX_UNINSTALL_FILE)
                if (len(raw), _sha(raw)) != (expected['bytes'], expected['sha256']):
                    raise TrustError('The restored A uninstaller differs from its captured bytes.')
        # Later valid user edits in A are retained: numeric/schema integrity is
        # rechecked without comparing this observation to the old raw hash.
        self._observe_v5(state)

    def _rollback(self, state, writer, installation):
        self._restore_data(state, writer, installation)
        # Only after genuine V5 is restored may A's wrapper/complete marker
        # allow ordinary application entrypoints to reopen that live root.
        inputs, pair = state['inputs'], state['inputs']['pairing']
        self.adapter.restore(self.root, inputs['proof_path'],
            pair['program_proof']['sha256'], pair['wrapper_sha256'], installation)
        self._verify_restored_a(state)
        self._event(state, 'rolled-back')

    def apply(self, repository, reviewed, *, cancelled=lambda: False):
        _require_bridge(self.policy, self.reviewer.bridge_source_commit)
        if (type(reviewed) is not SchemaTransitionReview or reviewed.library.root != self.data
                or reviewed.capacity_profile != self.capacity_profile):
            raise TrustError('The reviewed library does not match this transition.')
        check = lambda: _cancel(cancelled)
        with locked(self.work, '.update.lock'), self.idle_lease(), \
                self.adapter.maintenance.installation_lease(self.root, exclusive=True) as installation, \
                writer_lease(self.data) as writer:
            if os.path.lexists(self.journal):
                raise TrustError('Recover this transition first; a later retry uses a fresh recovery workspace.')
            before, now = self.anchor.load(), int(self.clock())
            if now + 300 < before.max_utc or before.sequence > self.policy.current_build:
                raise TrustError('Protected state or clock no longer admits this bridge.')
            # Publisher approval is refreshed while both actual owners are held.
            admitted = download_transition_package(self.reviewer, repository, reviewed, cancelled=cancelled)
            release = admitted.package.release
            if release.build <= max(before.sequence, self.policy.current_build):
                raise TrustError('Protected state refuses transition replay or downgrade.')
            self.adapter.verify_current(self.root)
            token = uuid4().hex
            stage = self.work / ('stage-' + token)
            previous = self.root.parent / ('.resonance-previous-' + token)
            failed = self.root.parent / ('.resonance-failed-' + token)
            data_work = self.data.parent / ('.resonance-schema-' + token)
            _separate(self.root, self.work, self.data, data_work)
            if any(os.path.lexists(path) for path in (stage, previous, failed, data_work)):
                raise TrustError('A transition destination already exists.')
            unpack(admitted.package, stage, replace(self.policy, data_schema=6), cancelled=cancelled)
            proof_hash, wrapper_hash = self.adapter.capture(self.root, stage, previous, release, token)
            check()
            # Never construct B on the live root. The genuine V5 constructor
            # borrows only the already-issued same-process writer capability.
            with TemporaryDirectory(prefix='.bridge-observation-', dir=self.data.parent) as tmp:
                observed = _observe_library(self.data, Path(tmp) / 'live.sqlite', cancelled,
                                            capacity_profile=self.capacity_profile)
            if observed != admitted.review.library:
                raise TrustError('The live V5 data changed before its genuine bridge constructor.')
            app = LibraryApp(self.data, writer_owner=writer)
            prepared = prepare_transition_data(app, admitted.review, data_work,
                                               writer_owner=writer, cancelled=cancelled)
            pairing = create_pairing(admitted, prepared, self.root, self.work,
                proof_sha256=proof_hash, wrapper_sha256=wrapper_hash, adapter=self.adapter,
                installation_owner=installation, writer_owner=writer, cancelled=cancelled)
            state = self._start(pairing, before, check)
            try:
                self._event(state, 'activating')
                self.adapter.activate(self.root, stage, release, previous / 'upgrade-proof.json',
                                      proof_hash, installation, cancelled)
                check()
                if not self.adapter.health(self.root, stage, release):
                    raise TrustError('The new managed B program failed health.')
                self.health_runner.run(self.adapter, self.root, pairing.path, pairing.sha256,
                                       installation, cancelled)
                check()
                self._unchanged_inputs(state, writer, installation)
                output, health_hash = self._health(state, check)
                self._event(state, 'health-checked', output=output, health_sha256=health_hash)
                self._publish_data(state, writer, installation, check)
                replacement = Anchor(release.build, release.sha256, max(before.max_utc, now))
                self.anchor.compare_and_set(before, replacement, guard=check)
                self._event(state, 'committed')
                self.adapter.maintenance.finish_upgrade(self.root,
                    proof_file=previous / 'upgrade-proof.json', proof_sha256=proof_hash,
                    owner=installation)
                self._event(state, 'complete')
            except BaseException as error:
                try:
                    current = self.anchor.load()
                    if current == before:
                        self._rollback(state, writer, installation)
                    elif (current.sequence, current.digest) != (release.build, release.sha256):
                        raise TrustError('Protected state changed; automatic rollback is refused.')
                except BaseException as recovery_error:
                    error.add_note('Paired recovery remains pending: ' + repr(recovery_error))
                raise
            return self._result(state)

    def _result(self, state):
        inputs = state['inputs']
        return dict(status=state['phase'], source_commit=inputs['pairing']['binding']['application']['source_commit'],
            schema=6 if state['phase'] == 'complete' else 5,
            transaction=state['record']['transaction'], journal=str(self.journal),
            previous=str(inputs['previous']), backup=str(inputs['backup_root']),
            backup_sha256=inputs['prepared']['backup']['manifest_sha256'],
            library_root=str(self.data), data_directory_replaced=False)

    def recover(self):
        if not os.path.lexists(self.journal):
            return {'status': 'nothing-to-recover'}
        with locked(self.work, '.update.lock'), self.idle_lease(), \
                self.adapter.maintenance.installation_lease(self.root, exclusive=True) as installation, \
                writer_lease(self.data) as writer:
            state = self._load()
            release, current = _release(state['inputs']), self.anchor.load()
            before = state['before']
            if (current.sequence, current.digest) == (release.build, release.sha256):
                if state['phase'] == 'rolled-back':
                    raise TrustError('A committed transition cannot be recorded as rolled back.')
                # New V6 edits are allowed: do not compare to the migration hash
                # or project old rows against the retained V5 baseline.
                self._observe_committed_v6()
                if not self.adapter.health(self.root, state['inputs']['stage'], release):
                    raise TrustError('Committed B needs reviewed program recovery; current V6 data was retained.')
                if state['phase'] == 'complete':
                    return self._result(state)
                if state['phase'] != 'data-published' and state['phase'] != 'committed':
                    raise TrustError('The committed data journal is incomplete; current V6 data was retained.')
                if state['phase'] == 'data-published':
                    self._event(state, 'committed')
                self.adapter.maintenance.finish_upgrade(self.root,
                    proof_file=state['inputs']['proof_path'],
                    proof_sha256=state['inputs']['pairing']['program_proof']['sha256'],
                    owner=installation)
                self._event(state, 'complete')
                return self._result(state)
            if current != before or state['phase'] in ('committed', 'complete'):
                raise TrustError('Protected state changed; automatic downgrade is refused.')
            if state['phase'] == 'rolled-back':
                self._verify_restored_a(state)
                return self._result(state)
            self._rollback(state, writer, installation)
            return self._result(state)
