"""Fixed B health for an A-owned schema5-to6 staged data copy.

The ordinary application entrypoints remain unchanged. This private helper
requires an actual borrowed native installation lease and exact A-owned pairing
digests before it opens the independent staged data root. The publisher chain
is A's fresh TUF verification, package unpack and fixed child invocation; the
lease and the JSON records are coordination/binding, not publisher signatures.

Only the separate staged catalog may be migrated. No live root, live sidecar,
program file, registration or protected update anchor is written here. A must
reap the child and independently revalidate its output before publication.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import re
import struct
import sys
from tempfile import NamedTemporaryFile
from time import monotonic

from .. import installation_lease as lease_protocol
from .. import managed_installation as managed_protocol
from ..storage import revisions
from ..storage.schema_identity import expected_schema_fingerprint
from ._files import (
    TrustError, directory, file_info, json_bytes, read_bytes,
    sync_directory)
from .schema_transition_snapshot import (
    DESTINATION_FINGERPRINT, SOURCE_FINGERPRINT,
    backup_profile_manifest, catalog_snapshot as _database,
    file_snapshot as _file, payload_snapshot as _payload)
from .schema_transition_records import MAX_RECORD, _absolute_root, _hash, _inputs


HEALTH_FILE = 'health-v6.json'


def _deadline(timeout):
    if type(timeout) is not int or not 1 <= timeout <= 1800:
        raise TrustError('Use a bounded staged health timeout.')
    end = monotonic() + timeout

    def check():
        if monotonic() >= end:
            raise TimeoutError('The staged schema health operation exceeded its deadline.')
    return check


def _migrate_staged(root, expected, check, *, capacity_profile=None):
    """Exercise ordinary B storage only; no jobs, sidecar restore or live writes."""
    _require_v6()
    root = directory(root)
    if root.name != 'staged-data' or not re.fullmatch(
            r'\.resonance-schema-[0-9a-f]{32}', root.parent.name):
        raise TrustError('Staged health accepts only the fixed private data path.')
    if os.path.lexists(root.parent / HEALTH_FILE):
        raise FileExistsError(root.parent / HEALTH_FILE)
    before = _database(root, 5, check, capacity_profile=capacity_profile)
    if (before['bytes'], before['sha256']) != (
            expected['database_bytes'], expected['database_sha256']):
        raise TrustError('The prepared V5 catalog changed before B health.')
    payload = _payload(root, check, capacity_profile=capacity_profile)
    check()
    # This is intentionally the ordinary constructor with its own actual native
    # writer guard. No live-root owner is borrowed across processes.
    from ..application import LibraryApp
    app = LibraryApp(root)
    if app.root != root or app.database != root / 'library.sqlite':
        raise TrustError('The application did not retain the exact staged data root.')
    check()
    after = _database(root, 6, check, capacity_profile=capacity_profile)
    if (before['legacy_sha256'], before['legacy_rows']) != (
            after['legacy_sha256'], after['legacy_rows']):
        raise TrustError('The migration changed existing source or research rows.')
    if _payload(root, check, capacity_profile=capacity_profile) != payload:
        raise TrustError('The migration changed staged source assets or sidecars.')
    return after, payload


def _record_failure(primary, stage, error):
    if primary is None:
        return error
    if error is not primary:
        primary.add_note(f'Additionally, {stage} failed: {type(error).__name__}: {error}')
    return primary


def _publish_health(root, value):
    """Publish a new record; every write, cleanup and durability failure fails.

    A visible record left by a failed attempt is retained recovery input, never
    a completed health receipt. Preserve the first exception and append
    cleanup failures as notes instead of replacing its cause.
    """
    raw = json_bytes(value)
    if len(raw) > MAX_RECORD:
        raise TrustError('The staged health receipt exceeds its byte allowance.')
    target = root / HEALTH_FILE
    stream = temporary = None
    primary = None
    try:
        stream = NamedTemporaryFile(prefix='.health-', dir=root, delete=False)
        temporary = Path(stream.name)
        if stream.write(raw) != len(raw):
            raise OSError('Incomplete staged health receipt write.')
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        primary = error
    if stream is not None:
        try:
            # Close before linking or unlinking, including on Windows.
            stream.close()
        except BaseException as error:
            primary = _record_failure(primary, 'closing the record stream', error)
    if primary is None:
        try:
            # Atomic no-replace publication; never overwrite an existing record.
            os.link(temporary, target)
        except BaseException as error:
            primary = error
    if temporary is not None:
        try:
            temporary.unlink(missing_ok=True)
        except BaseException as error:
            primary = _record_failure(primary, 'removing the record temporary', error)
        try:
            # Attempt directory durability even after unlink/link failure: a
            # completed link or retained temporary may already be visible.
            sync_directory(root)
        except BaseException as error:
            primary = _record_failure(primary, 'syncing the record directory', error)
    if primary is not None:
        raise primary
    return sha256(raw).hexdigest()




def _module_origin(module, packages):
    """Admit a real file or exactly one native namespace package location."""
    name = getattr(module, '__name__', '')
    if (type(name) is not str or not (name == 'carr_library' or name.startswith('carr_library.'))
            or any(not part.isidentifier() for part in name.split('.'))):
        raise TrustError('Invalid product module identity.')
    package_root = packages / 'carr_library'
    value = getattr(module, '__file__', None)
    if value is not None:
        path = Path(value).absolute()
        if not path.is_relative_to(package_root):
            raise TrustError('A product module loaded outside the installed B package.')
        file_info(path)
        return 'file', path
    spec = getattr(module, '__spec__', None)
    expected = packages.joinpath(*name.split('.'))
    locations = getattr(module, '__path__', None)
    if (spec is None or spec.origin is not None
            or not isinstance(spec.loader, importlib.machinery.NamespaceLoader)
            or spec.submodule_search_locations is None or locations is None):
        raise TrustError('A product namespace has no verifiable native origin.')
    actual = tuple(Path(path).absolute() for path in locations)
    declared = tuple(Path(path).absolute() for path in spec.submodule_search_locations)
    if actual != (expected,) or declared != actual:
        raise TrustError('A product namespace has an extra or retargeted package path.')
    directory(expected)
    return 'directory', expected


def _module_inventory(module, packages, program, owned, check):
    kind, path = _module_origin(module, packages)
    relative = path.relative_to(program).as_posix()
    if kind == 'directory':
        if relative not in owned['directories']:
            raise TrustError('An executing namespace directory is not in authenticated ownership.')
    elif owned['files'].get(relative) != _file(path, 32 * 1024**2, check)['sha256']:
        raise TrustError('An executing product module differs from installed ownership.')


def _runtime_prefix(program):
    if sys.flags.isolated != 1 or not sys.dont_write_bytecode:
        raise TrustError('The fixed B helper requires the installed interpreter with -I -B.')
    expected = program / 'app' / '.venv'
    if (Path(sys.prefix).absolute() != expected
            or Path(sys.executable).absolute() != expected / 'Scripts' / 'python.exe'):
        raise TrustError('The health process is not the exact installed B interpreter.')
    file_info(sys.executable)
    for module in tuple(sys.modules.values()):
        name = getattr(module, '__name__', '')
        if name == 'carr_library' or name.startswith('carr_library.'):
            _module_origin(module, expected / 'Lib' / 'site-packages')
    source = Path(__file__).absolute()
    if not source.is_relative_to(expected / 'Lib' / 'site-packages' / 'carr_library'):
        raise TrustError('The executing helper is not inside the installed B package.')
    return expected


def _program(program, inputs, check):
    """Validate bytes before loading fixed installed maintenance helper code."""
    _runtime_prefix(program)
    from .managed_installation import SETUP_FILE, validate_setup_receipt

    stage = inputs['stage']
    if {path.name for path in stage.iterdir()} != {SETUP_FILE, 'setup-build.json'}:
        raise TrustError('The authenticated setup stage contains unexpected paths.')
    check()
    target, proof = inputs['pairing']['binding']['application'], inputs['proof']
    receipt = validate_setup_receipt(stage / SETUP_FILE, inputs['receipt_raw'],
                                    source_commit=target['source_commit'], version=target['version'])
    managed_protocol.require_binding(proof, program, receipt['bundle_manifest_sha256'],
                                     receipt['setup_sha256'])
    tools = directory(program / 'maintenance')
    expected_helpers = {**receipt['maintenance_sha256'], SETUP_FILE: receipt['setup_sha256']}
    if {path.name for path in tools.iterdir()} != set(expected_helpers):
        raise TrustError('The installed maintenance inventory changed.')
    for name, expected in expected_helpers.items():
        check()
        if _file(tools / name, 16 * 1024**3 if name == SETUP_FILE else 32 * 1024**2, check)['sha256'] != expected:
            raise TrustError('An installed maintenance helper differs from the authenticated setup.')
    # These two modules are also installed in the application wheel. The fixed
    # lease/proof implementation must agree with the authenticated setup copy.
    for module, name in ((lease_protocol, 'installation_lease.py'),
                         (managed_protocol, 'managed_installation.py')):
        if _file(Path(module.__file__), 32 * 1024**2, check)['sha256'] != expected_helpers[name]:
            raise TrustError('The installed application and setup protocol copies differ.')
    helper = tools / 'maintenance.py'
    spec = importlib.util.spec_from_file_location('resonance_staged_health_maintenance', helper)
    maintenance = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(maintenance)
    check()
    marker = maintenance.marker(program)
    if marker['state'] != 'updating':
        raise TrustError('Staged schema health requires the existing pending managed update.')
    maintenance._upgrade_proof(program, receipt['bundle_manifest_sha256'],
        receipt['setup_sha256'], inputs['proof_path'],
        inputs['pairing']['program_proof']['sha256'])
    owned = maintenance.owned(program, receipt['bundle_manifest_sha256'],
                              receipt['setup_sha256'], allow_updating=True)
    if owned['maintenance'] != expected_helpers:
        raise TrustError('The installed owner receipt differs from the authenticated setup.')
    inventory = maintenance.inventory(program / 'app')
    if inventory != (owned['files'], owned['directories']):
        raise TrustError('The installed B application inventory changed.')
    bundle = maintenance.bundle(program / 'app', receipt['bundle_manifest_sha256'],
                                allow_installed=True)
    if (bundle['source_commit'] != target['source_commit']
            or read_bytes(program / 'app' / 'version.txt', 128).decode('utf-8').strip() != target['version']
            or not (program / 'app' / '.venv' / '.installation-complete').is_file()):
        raise TrustError('The installed B source, version or readiness differs from the paired target.')
    # Verify every already imported product file against the sealed ownership
    # inventory as well as its actual runtime origin.
    _runtime_prefix(program)
    for module in tuple(sys.modules.values()):
        name = getattr(module, '__name__', '')
        if name == 'carr_library' or name.startswith('carr_library.'):
            _module_inventory(module, program / 'app' / '.venv' / 'Lib' / 'site-packages',
                              program / 'app', owned, check)
    check()
    return dict(source_commit=target['source_commit'], version=target['version'],
        bundle_sha256=receipt['bundle_manifest_sha256'], setup_sha256=receipt['setup_sha256'],
        owner_sha256=marker['owner_sha256'], inventory_sha256=sha256(json_bytes(inventory)).hexdigest(),
        helper_sha256=_file(Path(__file__), 32 * 1024**2, check)['sha256'],
        interpreter_sha256=_file(Path(sys.executable), 1024**3, check)['sha256'])


def _require_v6():
    if (type(revisions.CURRENT_SCHEMA_VERSION) is not int or revisions.CURRENT_SCHEMA_VERSION != 6
            or set(revisions.SCHEMAS) != {1, 2, 3, 4, 5, 6}
            or expected_schema_fingerprint(5) != SOURCE_FINGERPRINT
            or expected_schema_fingerprint(6) != DESTINATION_FINGERPRINT):
        raise TrustError('Staged schema health requires the exact canonical V6 application.')


def _native_owner(owner):
    if (type(owner) is not tuple or len(owner) != 2
            or type(owner[0]) is not int or not 0 < owner[0] < 2**32
            or type(owner[1]) is not int or not 0 < owner[1] < 2**(8 * struct.calcsize('P'))):
        raise TrustError('The fixed child requires the actual parent native lease PID and handle.')
    if os.name != 'nt':
        raise TrustError('A borrowed installation handle is admitted only on actual Windows.')


def run_staged_health(program_root, pairing_path, pairing_sha256, *, owner, timeout=300):
    """Migrate only the paired staged catalog; return a bounded receipt digest.

    This API does not accept a review value, arbitrary data-root argument, TUF
    policy override or source-mode admission. The actual parent native handle
    is retained until every validation and receipt publication has finished.
    """
    _require_v6()
    _native_owner(owner)
    check = _deadline(timeout)
    program = _absolute_root(os.fspath(program_root))
    _hash(pairing_sha256)
    with lease_protocol.installation_lease(program, exclusive=True, owner=owner) as held:
        held.check(program, True)
        _runtime_prefix(program)
        inputs = _inputs(program, pairing_path, pairing_sha256)
        work = inputs['work']
        capacity_profile = inputs['pairing']['binding']['capacity_profile']
        if os.path.lexists(work / HEALTH_FILE):
            raise FileExistsError(work / HEALTH_FILE)
        installed = _program(program, inputs, check)
        check()
        from ..library_backup import verify_backup
        profile_manifest = backup_profile_manifest(inputs['backup_root'],
            inputs['prepared']['backup']['manifest_sha256'], check, capacity_profile=capacity_profile)
        deadline_cancelled = lambda: check() or False
        manifest = verify_backup(inputs['backup_root'],
            inputs['prepared']['backup']['manifest_sha256'],
            cancelled=deadline_cancelled, content_cancelled=deadline_cancelled)
        staged = inputs['prepared']['staged']
        if (manifest != profile_manifest
                or type(manifest.get('schema_version')) is not int or manifest['schema_version'] != 5
                or manifest.get('schema_fingerprint') != SOURCE_FINGERPRINT
                or manifest['database']['size_bytes'] != staged['database_bytes']
                or manifest['database']['sha256'] != staged['database_sha256']):
            raise TrustError('The verified V5 recovery backup is not the prepared staged catalog.')
        check()
        migrated, payload = _migrate_staged(inputs['staged_root'], staged, check,
                                           capacity_profile=capacity_profile)
        # Retain the staged root's ordinary native writer guard during final
        # readback and receipt publication. The live root owner stays in A.
        from ..ingest.writer_guard import exclusive_writer
        with exclusive_writer(inputs['staged_root']):
            if _inputs(program, pairing_path, pairing_sha256) != inputs:
                raise TrustError('A paired transition input changed during staged health.')
            if _program(program, inputs, check) != installed:
                raise TrustError('The installed B program changed during staged health.')
            if (_database(inputs['staged_root'], 6, check, capacity_profile=capacity_profile) != migrated
                    or _payload(inputs['staged_root'], check, capacity_profile=capacity_profile) != payload):
                raise TrustError('The validated staged output changed before receipt publication.')
            held.check(program, True)
            check()
            receipt = dict(schema=1, kind='carr-staged-schema-transition-health',
                status='STAGED_V6_VALIDATED', transaction=inputs['pairing']['transaction'],
                program_root=str(program), staged_directory='staged-data',
                pairing_sha256=pairing_sha256,
                prepared_sha256=inputs['pairing']['prepared']['sha256'],
                intent_sha256=inputs['prepared']['intent_sha256'],
                program_proof_sha256=inputs['pairing']['program_proof']['sha256'],
                setup_receipt_sha256=inputs['pairing']['setup_receipt']['sha256'],
                backup_manifest_sha256=inputs['prepared']['backup']['manifest_sha256'],
                plan_sha256=inputs['pairing']['binding']['plan_sha256'],
                application_sha256=inputs['pairing']['binding']['application']['sha256'],
                program=installed, staged=migrated, preserved_payload=payload)
            digest = _publish_health(work, receipt)
            return dict(status=receipt['status'], receipt=str(work / HEALTH_FILE), sha256=digest)


class _PrivateArgumentParser(ArgumentParser):
    def error(self, message):
        # Do not echo private command-line values across the child boundary.
        self.print_usage(sys.stderr)
        self.exit(2, f'{self.prog}: invalid arguments; use --help for accepted options.\n')


def main(argv=None):
    parser = _PrivateArgumentParser(
        prog='python -m carr_library.security.schema_transition_health',
        description=__doc__)
    parser.add_argument('--program-root', type=Path, required=True)
    parser.add_argument('--pairing', type=Path, required=True)
    parser.add_argument('--pairing-sha256', required=True)
    parser.add_argument('--lease-pid', type=int, required=True)
    parser.add_argument('--lease-handle', type=int, required=True)
    parser.add_argument('--timeout', type=int, default=300)
    args = parser.parse_args(argv)
    try:
        result = run_staged_health(args.program_root, args.pairing, args.pairing_sha256,
                                  owner=(args.lease_pid, args.lease_handle), timeout=args.timeout)
    except Exception as error:
        # stderr crosses the child-process boundary. Exception messages and
        # notes can contain private paths, source content or provider secrets.
        if isinstance(error, TrustError):
            category = 'trust validation'
        elif isinstance(error, TimeoutError):
            category = 'deadline exceeded'
        elif isinstance(error, OSError):
            category = 'filesystem or operating system'
        else:
            category = 'internal error'
        print('Staged schema health failed: ' + category, file=sys.stderr)
        return 1
    print(json_bytes(result).decode('utf-8'), end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
