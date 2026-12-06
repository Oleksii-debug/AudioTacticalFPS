"""Actual immutable installed V5 data through the explicit V6 maintenance host.

Run only after the separate current-schema managed probe has uninstalled its
owned program. This adds one narrowly supported schema transition; it does not
turn that current-host-data scenario into an actual-A data migration proof.
Publisher keys and the protected vault identity are synthetic and owned here.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory, TemporaryFile
import time
import uuid
from zipfile import ZipFile

from carr_library.application import LibraryApp, open_existing_library
from carr_library.audio.capture_process import start_owned_process, stop_owned_process
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.security import academic_migration as migration
from carr_library.security import maintenance as maintenance_entry
from carr_library.security._files import TrustError, json_bytes, read_bytes, locked
from carr_library.security.anchors import Anchor, WindowsVaultAnchor
from carr_library.security.managed_installation import WindowsManagedSetupAdapter

HERE = Path(__file__).resolve().parent
SOURCE_A = '665acf2c1fdb5a30a05ef31c482eb02dcaf1e141'
OWNED_SECONDS = 660
# Child work must leave room for the existing final host inventory and vault
# cleanup. Their actual time remains inside the same aggregate deadline.
FINALIZATION_SECONDS = 10
CRITERIA = (
    'immutable_installed_a_v5_source',
    'actual_public_a_import',
    'actual_public_a_v5_reference',
    'reviewed_external_v6_host_and_target',
    'actual_health_failure_and_v5_inverse',
    'old_a_reopens_after_rollback',
    'verified_preupdate_v5_snapshot',
    'committed_v6_and_protected_anchor',
    'explicit_recovery_on_both_sides',
    'complete_catalog_and_original_preserved',
    'fresh_v5_restore_then_normal_v6_open',
    'complete_previous_a_retained',
    'new_edition_refuses_inverse_without_data_loss',
    'committed_recovery_preserves_new_edition',
    'actual_standard_uninstall',
)
NEW_EDITION = 'Друге, виправлене — owned native probe'

# This authored fixture is executed by the actual installed A or B interpreter
# with -I. It never adds a source checkout or the external host to sys.path.
# The expected complete package payload comes from the already source-verified
# sealed wheel, including package data and bootstrap, not a selected module list.
INSTALLED_DATA = r"""
from contextlib import closing
from hashlib import sha256
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys

mode, program, data, expected_file, expected_sha, seed_file, output_file = sys.argv[1:]
program, data = Path(program).resolve(), Path(data)
raw = Path(expected_file).read_bytes()
assert sha256(raw).hexdigest() == expected_sha
expected = json.loads(raw)
assert Path(sys.executable).resolve() == program / 'app/.venv/Scripts/python.exe'
assert Path(sys.prefix).resolve() == program / 'app/.venv'
assert sys.flags.isolated and sys.dont_write_bytecode
import carr_library
import bootstrap
from carr_library.application import LibraryApp
from carr_library.installation_lease import application_lease
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION
from carr_library.research.academic_library import AcademicLibrary
assert CURRENT_SCHEMA_VERSION == expected['schema_version']
assert importlib.metadata.version('universal-research-library') == expected['version']
roots = {'carr_library': Path(carr_library.__file__).resolve().parent,
         'bootstrap': Path(bootstrap.__file__).resolve().parent}
assert all(p.is_relative_to(Path(sys.prefix).resolve()) for p in roots.values())

def inventory():
    values = {}
    for name, root in roots.items():
        for path in root.rglob('*'):
            relative = path.relative_to(root)
            if '__pycache__' in relative.parts:
                continue
            info = path.lstat()
            assert not path.is_symlink() and not getattr(info, 'st_file_attributes', 0) & 0x400
            if stat.S_ISDIR(info.st_mode):
                continue
            assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            key = name + '/' + relative.as_posix()
            assert key in expected['payload']
            assert info.st_size <= 16 * 1024**2
            content = path.read_bytes()
            values[key] = {'bytes': len(content), 'sha256': sha256(content).hexdigest()}
    assert values == expected['payload']
    return sha256(json.dumps(values, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

before = inventory()
seed = None if mode == 'seed' else json.loads(Path(seed_file).read_bytes())['data']
source_text = ('Original immutable Ukrainian source. Незмінне джерело.\f'
               'Second unchanged Slovak source. Nezmenený prameň.')
with application_lease():
    app = LibraryApp(data)
    try:
        if mode == 'seed':
            assert expected['schema_version'] == 5
            workspace = app.create_workspace('Immutable A native V5 data')
            result = app.add_text(workspace, 'Actual A retained source', source_text)
            assert result['state'] == 'complete'
            with app.write(workspace) as db:
                reference = AcademicLibrary(db, workspace).create(
                    title='Actual A reference — Дослідження', authors=('Original author',),
                    year='1998', notes='Original private bibliography notes.')
            reference_id = reference.id
        else:
            assert mode in ('check', 'set-new-edition', 'check-new-edition')
            workspace = seed['workspace']
            reference_id = seed['reference']['id']
        new_edition = 'Друге, виправлене — owned native probe'
        if mode == 'set-new-edition':
            assert expected['schema_version'] == 6
            with app.write(workspace) as db:
                library = AcademicLibrary(db, workspace)
                original = library.get(reference_id)
                assert original.edition == ''
                library.update(reference_id, expected=original, edition=new_edition)
        with app.read(workspace) as db:
            reference = AcademicLibrary(db, workspace).get(reference_id)
            publication_edition = getattr(reference, 'edition', '')
            assert publication_edition == (new_edition if mode.endswith('new-edition') else '')
            reference_data = dict(id=reference.id, title=reference.title,
                authors=list(reference.authors), year=reference.year, notes=reference.notes,
                edition_id=reference.edition_id, created_utc=reference.created_utc)
        books = app.browse(workspace)
        assert len(books) == 1
        book = books[0]
        found = app.search(workspace, 'immutable')
        assert found and found[0].quote == 'immutable'
        quote = app.copy(workspace, found[0].ref, found[0].revision, field='quote')
        assert quote == 'immutable'
        original = app.assets.resolve(book.asset).read_bytes()
        assert original == source_text.encode('utf-8')
        record = {'workspace': workspace, 'edition': book.edition_id,
                  'revision': found[0].revision, 'asset': book.asset,
                  'original_bytes': len(original), 'original_sha256': sha256(original).hexdigest(),
                  'quote_sha256': sha256(quote.encode()).hexdigest(), 'reference': reference_data}
        assert record['asset'] == record['original_sha256']
        if seed is not None:
            assert record == seed
        with closing(sqlite3.connect(app.database.as_uri() + '?mode=ro', uri=True)) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == expected['schema_version']
    finally:
        close = getattr(app, 'close_search', None)
        if close is not None:
            assert callable(close) and close() is True
after = inventory()
assert after == before
assert Path(expected_file).read_bytes() == raw
origins = {}
for name, module in tuple(sys.modules.items()):
    family = name.split('.')[0]
    if family not in roots:
        continue
    origin = getattr(module, '__file__', None)
    if origin is not None:
        path = Path(origin).resolve()
        assert path.is_relative_to(roots[family])
        origins[name] = str(path)
    else:
        paths = tuple(Path(p).resolve() for p in module.__spec__.submodule_search_locations)
        assert paths == (roots[family].joinpath(*name.split('.')[1:]),)
report = {'schema': 'carr-installed-schema-data/1', 'status': 'PASS',
          'publication_edition': publication_edition,
          'operation': mode, 'schema_version': expected['schema_version'],
          'source_commit': expected['source_commit'], 'python': str(Path(sys.executable).resolve()),
          'package_files': len(expected['payload']), 'package_sha256': after,
          'expected_payload_sha256': expected_sha, 'origins': origins, 'data': record}
with Path(output_file).open('x', encoding='utf-8') as stream:
    json.dump(report, stream, ensure_ascii=False, sort_keys=True)
    stream.write('\n')
print(json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)
"""


def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _schema(path):
    with closing(sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True)) as db:
        return db.execute('PRAGMA user_version').fetchone()[0]


def _json(path, maximum=2 * 1024**2):
    return json.loads(read_bytes(path, maximum).decode('utf-8'))


def _write(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write('\n')


def _work_remaining(deadline, maximum):
    value = deadline - time.monotonic() - FINALIZATION_SECONDS
    if value <= 1:
        raise TimeoutError('The explicit native migration scenario exhausted its work budget.')
    return min(maximum, value)


def _finished_elapsed(deadline):
    elapsed = time.monotonic() - (deadline - OWNED_SECONDS)
    if elapsed > OWNED_SECONDS:
        raise TimeoutError('The native migration exceeded its finite owned deadline.')
    return elapsed


def _git_read(repository, arguments, request, maximum, deadline, report):
    """One finite, owned Git family; never accumulate unbounded pipe output."""
    executable = shutil.which('git')
    if executable is None:
        raise ValueError('Required local Git executable is unavailable.')
    environment = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0',
                       GIT_ALLOW_PROTOCOL='')
    command = [str(Path(executable).resolve()), '--no-replace-objects', '-C',
               str(repository), *arguments]
    until = time.monotonic() + _work_remaining(deadline, 20)
    with TemporaryDirectory(dir=report, prefix='source-git-') as scratch:
        request_path = Path(scratch) / 'request'
        request_path.write_bytes(request)
        with request_path.open('rb') as incoming, TemporaryFile(dir=scratch) as output, \
                TemporaryFile(dir=scratch) as errors:
            process = start_owned_process(command, cwd=repository, env=environment,
                                          stdin_file=incoming, stdout=output, stderr=errors)
            try:
                while True:
                    if (os.fstat(output.fileno()).st_size > maximum
                            or os.fstat(errors.fileno()).st_size > 64 * 1024):
                        raise ValueError('Git source response exceeded its finite byte bound.')
                    if time.monotonic() >= until:
                        raise TimeoutError('Git source verification exhausted its finite deadline.')
                    code = process.poll()
                    if code is not None:
                        if code != 0:
                            raise ValueError('Required source commit or Git blob is not available locally.')
                        break
                    time.sleep(.01)
            finally:
                stop_owned_process(process)
            _work_remaining(deadline, 20)
            output.seek(0)
            raw = output.read(maximum + 1)
            if len(raw) > maximum or os.fstat(errors.fileno()).st_size > 64 * 1024:
                raise ValueError('Git source response exceeded its finite byte bound.')
            return raw


def _source_objects(repository, identities, maximum, deadline, report):
    """Read only the verifier's selected fresh objects, then verify every frame."""
    identities = sorted(set(identities))
    if (not identities or len(identities) > 10000
            or any(not re.fullmatch('[0-9a-f]{40}', value) for value in identities)):
        raise ValueError('Invalid bounded source object selection.')
    request = ''.join(value + '\n' for value in identities).encode('ascii')
    headers = _git_read(repository, ('cat-file', '--batch-check'), request,
                        128 * len(identities), deadline, report).splitlines()
    if len(headers) != len(identities):
        raise ValueError('The source object inventory is incomplete.')
    sizes = []
    for identity, header in zip(identities, headers):
        match = re.fullmatch(identity.encode() + rb' blob (0|[1-9][0-9]*)', header)
        if match is None or int(match[1]) > maximum:
            raise ValueError('A selected source blob is missing, changed or oversized.')
        sizes.append(int(match[1]))
    if sum(sizes) > maximum:
        raise ValueError('The selected source blobs exceed their aggregate byte bound.')
    bound = sum(size + len(header) + 2 for size, header in zip(sizes, headers))
    raw = _git_read(repository, ('cat-file', '--batch'), request, bound, deadline, report)
    result, offset = {}, 0
    for identity, header, size in zip(identities, headers, sizes):
        prefix = header + b'\n'
        if raw[offset:offset + len(prefix)] != prefix:
            raise ValueError('The source blob response identity or size changed.')
        offset += len(prefix)
        content = raw[offset:offset + size]
        offset += size
        if (len(content) != size or raw[offset:offset + 1] != b'\n'
                or sha1(b'blob ' + str(size).encode() + b'\0' + content).hexdigest() != identity):
            raise ValueError('A source blob response is truncated or differs from its Git identity.')
        offset += 1
        result[identity] = content
    if offset != len(raw):
        raise ValueError('Unexpected trailing source blob response.')
    return result


def _verify_source_wheel(wheel, repository, commit, verifier, deadline, report):
    """Keep the complete verifier; batch its immutable Git reads for this call."""
    original_git, original_blob = verifier._git, verifier._blob
    bound_entries, objects = None, None
    repository = Path(repository).absolute()

    def git(selected, *arguments):
        if Path(selected).absolute() != repository:
            raise ValueError('Source verification selected another repository.')
        return _git_read(repository, arguments, b'', 2 * verifier.MAX_UNPACKED,
                         deadline, report)

    def source_blob(selected, entries, name):
        nonlocal bound_entries, objects
        row = entries.get(name)
        if row is None or row[0] not in ('100644', '100755') or row[1] != 'blob':
            raise ValueError('Required regular source file is absent: ' + name)
        if Path(selected).absolute() != repository:
            raise ValueError('Source verification selected another repository.')
        if objects is None:
            project_name = verifier.PROJECT + '/pyproject.toml'
            if name != project_name:
                raise ValueError('The complete source verifier must admit its project first.')
            project_raw = original_blob(selected, entries, name)
            if sha1(b'blob ' + str(len(project_raw)).encode() + b'\0' + project_raw).hexdigest() != row[2]:
                raise ValueError('The committed project bytes differ from their Git identity.')
            project = verifier.tomllib.loads(project_raw.decode('utf-8'))
            admitted, _ = verifier._inventory(project, entries)
            names = {project_name, *admitted.values()}
            for pattern in project.get('project', {}).get('license-files', []):
                names.update(path for path in entries
                             if verifier._pattern(path[len(verifier.PROJECT) + 1:], pattern))
            rows = [entries.get(path) for path in names]
            if any(row is None or row[0] not in ('100644', '100755') or row[1] != 'blob'
                   for row in rows):
                raise ValueError('A selected source file is not an ordinary Git blob.')
            objects = _source_objects(repository, [row[2] for row in rows],
                                      2 * verifier.MAX_UNPACKED, deadline, report)
            bound_entries = entries
        if entries is not bound_entries or row[2] not in objects:
            raise ValueError('The complete verifier selected another source inventory.')
        return objects[row[2]]

    verifier._git, verifier._blob = git, source_blob
    try:
        return verifier.verify_application_wheel(wheel, repository, commit)
    finally:
        verifier._git, verifier._blob = original_git, original_blob


def _installed_payload(root, repository, commit, version, schema_version, label, report,
                       source_verifier, managed, deadline):
    """Read the sealed wheel and existing exact Git verifier; execute no wheel."""
    manifest = _json(root / 'app/bundle-manifest.json')
    if manifest.get('source_commit') != commit:
        raise RuntimeError('The actual installed bundle names another source commit.')
    names = [name for name in manifest['files']
             if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
    if len(names) != 1:
        raise RuntimeError('The installed bundle must contain one exact application wheel.')
    wheel = root / 'app' / names[0]
    source = _verify_source_wheel(wheel, repository, commit, source_verifier, deadline, report)
    if (source['wheel_sha256'] != manifest['files'][names[0]]
            or source['project_version'] != version):
        raise RuntimeError('The installed wheel differs from its sealed source and version.')
    payload = {}
    with ZipFile(wheel) as archive:
        infos = archive.infolist()
        if len(infos) > 10000 or sum(item.file_size for item in infos) > 128 * 1024**2:
            raise RuntimeError('The already-verified application wheel exceeds its fixture bound.')
        for info in infos:
            if info.is_dir() or not info.filename.startswith(('carr_library/', 'bootstrap/')):
                continue
            if info.file_size > 16 * 1024**2 or info.filename in payload:
                raise RuntimeError('Invalid installed payload identity entry.')
            raw = archive.read(info)
            payload[info.filename] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
    if (not payload or not any(name.startswith('bootstrap/') for name in payload)
            or managed.sha_file(wheel) != source['wheel_sha256']):
        raise RuntimeError('The sealed application wheel changed during payload review.')
    expected = dict(source_commit=commit, version=version, schema_version=schema_version,
                    wheel_sha256=source['wheel_sha256'], payload=payload)
    path = report / (label + '-expected-installed-payload.json')
    _write(path, expected)
    _write(report / (label + '-source-wheel.json'), source)
    return path, managed.sha_file(path), source


def probe(setup_a, evidence_a, prepared_b, source_a, source_b, source_a_repository, work, report):
    if os.name != 'nt' or not sys.flags.isolated or source_a != SOURCE_A:
        raise RuntimeError('Use the isolated Windows host and the exact immutable reviewed A source.')
    import carr_library
    if Path(carr_library.__file__).resolve().is_relative_to(HERE.parent / 'src'):
        raise RuntimeError('The native host must use its independently installed current wheel.')
    managed = _load('carr_academic_existing_managed_probe', HERE / 'windows_managed_update_smoke.py')
    standard = _load('carr_academic_existing_standard_probe', HERE / 'windows_standard_installer_smoke.py')
    builder = _load('carr_academic_existing_target_builder',
                    HERE.parent / 'packaging/windows_installer/create_update_target.py')
    wrapper = _load('carr_academic_existing_external_host',
                    HERE.parent / 'packaging/windows_installer/managed_update.py')
    source_verifier = _load('carr_academic_existing_source_wheel',
                           HERE.parent / 'packaging/source_wheel.py')
    maintenance = builder.builder.maintenance
    record_a = managed._evidence(setup_a, evidence_a, source_a)
    if not re.fullmatch('[0-9a-f]{40}', source_b) or source_b == source_a:
        raise RuntimeError('Supply the exact distinct current B source commit.')
    if standard.registry() is not None:
        raise RuntimeError('The preceding native probe has not removed its owned installation.')
    menu = Path(os.environ['APPDATA']) / 'Microsoft/Windows/Start Menu/Programs/Resonance'
    if os.path.lexists(menu):
        raise RuntimeError('Preexisting Resonance shortcuts are not owned by this probe.')
    if work == report or work.is_relative_to(report) or report.is_relative_to(work):
        raise RuntimeError('Native work and report roots must be distinct.')
    work.mkdir(parents=False, exist_ok=False)
    report.mkdir(parents=False, exist_ok=False)
    deadline = time.monotonic() + OWNED_SECONDS
    completed = []

    def remaining(maximum):
        return _work_remaining(deadline, maximum)

    def owned(command, label, *, maximum=300, success=True):
        return standard.owned_process(command, cwd=work, log=report / (label + '.log'),
                                      timeout=remaining(maximum), success=success)

    def passed(name):
        if name not in CRITERIA or name in completed:
            raise RuntimeError('Unexpected or duplicate native migration criterion.')
        completed.append(name)
        print('ACADEMIC_NATIVE_PASS ' + name, flush=True)

    root = work / 'Actual immutable A then B Україна Ω'
    data = work / 'actual A V5 research'
    recovery = work / 'explicit V6 host recovery'
    common = ['/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-']
    target = work / 'prepared target'
    target_report = builder.create_update_target(prepared_b, source_b, target)
    if target_report['bundle_manifest_sha256'] == record_a['bundle_manifest_sha256']:
        raise RuntimeError('A and B must be distinct exact sealed bundles.')
    owned([setup_a, *common, '/DIR=' + str(root),
           '/LOG=' + str(report / 'install-A-inno.log')], 'install-A-process')
    native = WindowsManagedSetupAdapter(maintenance)
    native.verify_current(root)
    a_payload, a_digest, a_source = _installed_payload(
        root, source_a_repository, source_a, record_a['application_version'], 5,
        'immutable-A', report, source_verifier, managed, deadline)

    def installed(mode, payload, checksum, label, *, seed=None):
        output = report / (label + '.json')
        owned([root / 'app/.venv/Scripts/python.exe', '-I', '-B', '-X', 'utf8',
               '-c', INSTALLED_DATA, mode, root, data, payload, checksum,
               '' if seed is None else seed, output], label, maximum=120)
        value = _json(output)
        if (value.get('schema') != 'carr-installed-schema-data/1'
                or value.get('status') != 'PASS'
                or value.get('operation') != mode
                or value.get('expected_payload_sha256') != checksum
                or type(value.get('package_files')) is not int or value['package_files'] <= 0):
            raise RuntimeError('The actual installed interpreter did not prove its source and data.')
        return output, value

    seed_path, seeded = installed('seed', a_payload, a_digest, 'actual-A-seed')
    if (seeded['schema_version'] != 5 or seeded['source_commit'] != source_a
            or _schema(data / 'library.sqlite') != 5):
        raise RuntimeError('The immutable installed A did not create genuine V5 data.')
    passed('immutable_installed_a_v5_source')
    passed('actual_public_a_import')
    if (seeded.get('publication_edition') != ''
            or seeded['data'].get('reference', {}).get('notes') != 'Original private bibliography notes.'):
        raise RuntimeError('Immutable installed A did not create and read its actual V5 reference.')
    passed('actual_public_a_v5_reference')
    workspace, source_data = seeded['data']['workspace'], seeded['data']
    before_catalog = migration.catalog(data / 'library.sqlite', required=5)
    native_data_identity = tuple((p.stat().st_dev, p.stat().st_ino)
                                for p in (data, data / 'library.sqlite', data / 'originals'))

    def same_original():
        if tuple((p.stat().st_dev, p.stat().st_ino)
                 for p in (data, data / 'library.sqlite', data / 'originals')) != native_data_identity:
            raise RuntimeError('The live research root, database or original directory was replaced.')
        originals = tuple((data / 'originals').glob(source_data['asset'] + '.*'))
        if (len(originals) != 1 or originals[0].stat().st_size != source_data['original_bytes']
                or managed.sha_file(originals[0]) != source_data['original_sha256']):
            raise RuntimeError('The genuine A retained original changed.')

    def same_data(required):
        same_original()
        if migration.catalog(data / 'library.sqlite', required=required) != before_catalog:
            raise RuntimeError('The complete typed research catalog changed outside the one empty edition column.')

    same_data(5)
    old_marker = read_bytes(root / maintenance.MARKER, 8192)
    old_owner = read_bytes(root / maintenance.OWNER, maintenance.MAX_MANIFEST)
    old_wrapper = native.registration.snapshot(root)
    old_uninstall = {name: managed.sha_file(root / name) for name in ('unins000.exe', 'unins000.dat')}
    old_inventory = maintenance.inventory(root / 'app')
    repository = work / 'synthetic signed V6 repository'
    policy = managed._repository(repository, target / target_report['target'], target_report)
    if policy.data_schema != 6:
        raise RuntimeError('The independent current host must retain its actual V6 target policy.')
    bootstrap = work / 'reviewed root.json'
    bootstrap.write_bytes(policy.bootstrap)
    bootstrap_digest = policy.bootstrap_sha256
    target_digest = target_report['sha256']
    cache = work / 'verified target cache'
    token = uuid.uuid4().hex
    profile = 'native-academic-' + token
    anchor = WindowsVaultAnchor('carr/provider/' + profile + '/' + token,
        sha256(str(root).encode('utf-8')).hexdigest(), product=policy.product, profile_id=profile)
    owners = (wrapper._owner(root), wrapper._owner(data),
              wrapper._owner(recovery, allow_absent=True),
              wrapper._owner(cache, allow_absent=True))
    package, host_paths, host_before = wrapper._host(owners)
    wrapper._loaded_origins(package, host_before['package'])
    if {name: Path(path).absolute() for name, path in maintenance.HELPERS.items()} != host_paths:
        raise RuntimeError('The native scenario loaded another maintenance helper closure.')
    host_digest = sha256(json.dumps(host_before, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    external_proofs = []

    def arguments(action):
        values = [action, '--program', str(root), '--data', str(data),
                  '--recovery', str(recovery), '--repository', str(repository),
                  '--bootstrap', str(bootstrap), '--bootstrap-sha256', bootstrap_digest,
                  '--product', policy.product, '--channel', policy.channel,
                  '--current-build', str(policy.current_build), '--cache', str(cache),
                  '--target', 'managed-update.zip',
                  '--anchor-profile', profile, '--anchor-reference', anchor.reference,
                  '--data-migration', migration.NAME]
        if action == 'apply':
            values.extend(('--package-sha256', target_digest))
        return values

    def external(action, label):
        log = report / (label + '.log')
        owned([sys.executable, '-I', '-B', '-X', 'utf8',
               HERE.parent / 'packaging/windows_installer/managed_update.py',
               *arguments(action)], label, maximum=remaining(300))
        rows = [json.loads(line) for line in read_bytes(log, 2 * 1024**2).decode('utf-8').splitlines()
                if line.startswith('{') and line.endswith('}')]
        results = [row for row in rows if row.get('schema') == 'carr-managed-maintenance/1']
        proofs = [row for row in rows if row.get('schema') == 'carr-maintenance-host-proof/1']
        if (len(results) != 1 or len(proofs) != 1
                or results[0].get('operation') != action
                or results[0].get('bootstrap_sha256') != bootstrap_digest
                or results[0].get('source_kind') != 'local'
                or results[0].get('target') != 'managed-update.zip'
                or results[0].get('data_migration') != migration.NAME
                or results[0].get('data_retargeted') is not False
                or proofs[0].get('source_and_installed_unchanged') is not True
                or proofs[0].get('host_sha256') != host_digest
                or proofs[0].get('package_files') != len(host_before['package'])):
            raise RuntimeError('The explicit external V6 entry lost its exact source or migration binding.')
        external_proofs.append(proofs[0])
        return results[0]

    def record():
        value = _json(recovery / 'managed-activation.json', 16384)
        if (value.get('version') != 2 or value.get('data') != str(data)
                or value.get('migration', {}).get('name') != migration.NAME
                or value['migration']['catalog'] != before_catalog):
            raise RuntimeError('The actual V5 transition did not persist its exact version-two proof.')
        return value

    old_anchor = Anchor(1, record_a['setup_sha256'], int(time.time()))
    provisioned = completed_operations = False
    original_error = None
    rollback_backup = None
    accepted = None
    try:
        # This random fixture identity is the only protected state we provision.
        anchor.vault.put(anchor.vault_reference, anchor.vault_binding, anchor.encode(old_anchor))
        provisioned = True
        if anchor.load() != old_anchor:
            raise RuntimeError('The actual Windows vault did not retain the fixture anchor.')
        passed('reviewed_external_v6_host_and_target')
        actual_health = native.health
        actual_run = native.bundle._run_owned
        health_observed = []

        def bounded_native(command, *, root, timeout):
            # Forward every operation to the same genuine family owner. Only
            # its finite timeout is reduced to this scenario's remaining budget.
            return actual_run(command, root=root, timeout=remaining(timeout))

        def reject_after_real_health(*args):
            if not actual_health(*args):
                raise RuntimeError('Actual B health failed before the intentional refusal: ' +
                                   str(getattr(native, 'health_failure', None) or 'unclassified'))
            same_data(6)
            health_observed.append(dict(schema_version=6, real_installed_B_health='PASS',
                                        catalog=before_catalog))
            return False

        actual_factory = maintenance_entry.WindowsManagedSetupAdapter
        def selected(owner):
            if owner is not maintenance:
                raise RuntimeError('The actual entry selected another current maintenance owner.')
            return native

        native.bundle._run_owned = bounded_native
        native.health = reject_after_real_health
        maintenance_entry.WindowsManagedSetupAdapter = selected
        try:
            try:
                # Only a genuinely successful B health result is refused.
                # The public parser, TUF client, idle owners, V5 backup,
                # migration, inverse and real Inno wrapper all execute.
                maintenance_entry.main(arguments('apply'), maintenance=maintenance)
            except TrustError as error:
                if 'complete health check' not in str(error):
                    raise
            else:
                raise RuntimeError('The intentional native health refusal did not roll back.')
        finally:
            maintenance_entry.WindowsManagedSetupAdapter = actual_factory
            native.health = actual_health
            native.bundle._run_owned = actual_run
        if len(health_observed) != 1:
            raise RuntimeError('Exactly one actual V6/B health check must precede the intentional refusal.')
        _write(report / 'real-B-health-before-inverse.json', health_observed[0])
        rolled = record()
        if (rolled['phase'] != 'rolled-back'
                or read_bytes(root / maintenance.MARKER, 8192) != old_marker
                or read_bytes(root / maintenance.OWNER, maintenance.MAX_MANIFEST) != old_owner
                or native.registration.snapshot(root) != old_wrapper
                or {name: managed.sha_file(root / name) for name in old_uninstall} != old_uninstall
                or maintenance.inventory(root / 'app') != old_inventory
                or anchor.load() != old_anchor):
            raise RuntimeError('The actual failed transition did not restore the exact A installation and anchor.')
        same_data(5)
        passed('actual_health_failure_and_v5_inverse')
        _, reopened_a = installed('check', a_payload, a_digest, 'actual-A-reopens-V5', seed=seed_path)
        if (reopened_a['schema_version'] != 5 or reopened_a['source_commit'] != source_a
                or reopened_a['package_sha256'] != seeded['package_sha256']):
            raise RuntimeError('The genuinely restored immutable A cannot reopen its V5 research.')
        owned([root / 'app/ResearchLibrary.exe', '--check-installation'],
              'restored-A-native-installation', maximum=120)
        passed('old_a_reopens_after_rollback')
        rollback_backup = recovery / rolled['backup']
        old_manifest = verify_backup(rollback_backup, rolled['backup_sha256'])
        if (old_manifest['schema_version'] != 5 or _schema(rollback_backup / 'library.sqlite') != 5
                or migration.catalog(rollback_backup / 'library.sqlite', required=5) != before_catalog):
            raise RuntimeError('The failed transition did not preserve a complete exact V5 snapshot.')
        _write(report / 'rollback-V5-manifest.json', old_manifest)
        passed('verified_preupdate_v5_snapshot')
        recovered_a = external('recover', 'external-recover-A5')
        if recovered_a['status'] != 'rolled-back':
            raise RuntimeError('Explicit recovery did not preserve the completed V5/A rollback.')
        same_data(5)

        accepted = external('apply', 'external-commit-B6')
        committed = record()
        committed_anchor = anchor.load()
        if (accepted['status'] != 'complete' or committed['phase'] != 'complete'
                or accepted.get('reviewed_package_sha256') != target_digest
                or (committed_anchor.sequence, committed_anchor.digest) != (2, target_digest)):
            raise RuntimeError('The explicit V6 host did not commit the real transition and protected anchor.')
        same_data(6)
        b_payload, b_digest, b_source = _installed_payload(
            root, HERE.parent.parent, source_b, target_report['application_version'], 6,
            'current-B', report, source_verifier, managed, deadline)
        _, opened_b = installed('check', b_payload, b_digest, 'actual-B-opens-V6', seed=seed_path)
        if opened_b['schema_version'] != 6 or opened_b['source_commit'] != source_b:
            raise RuntimeError('The actual current B package did not open its migrated V6 research.')
        owned([root / 'app/ResearchLibrary.exe', '--check-installation'],
              'committed-B-native-installation', maximum=120)
        passed('committed_v6_and_protected_anchor')
        recovered_b = external('recover', 'external-recover-B6')
        if (recovered_b['status'] != 'complete' or anchor.load().sequence != 2
                or len(external_proofs) != 3
                or any(proof['host_sha256'] != host_digest for proof in external_proofs)):
            raise RuntimeError('Explicit recovery did not retain B under the same verified external host.')
        same_data(6)
        passed('explicit_recovery_on_both_sides')
        passed('complete_catalog_and_original_preserved')
        accepted_backup = Path(accepted['backup'])
        saved = verify_backup(accepted_backup, accepted['backup_sha256'])
        if (saved['schema_version'] != 5 or _schema(accepted_backup / 'library.sqlite') != 5
                or migration.catalog(accepted_backup / 'library.sqlite', required=5) != before_catalog):
            raise RuntimeError('The committed update lost its exact independently verified pre-update V5 snapshot.')
        _write(report / 'committed-preupdate-V5-manifest.json', saved)
        fresh = restore_backup(accepted_backup, work / 'fresh restored V5', accepted['backup_sha256'])
        if _schema(fresh / 'library.sqlite') != 5:
            raise RuntimeError('Passive restore must preserve V5 before the normal current opener.')
        restored = LibraryApp(fresh)
        if (_schema(restored.database) != 6
                or migration.catalog(restored.database, required=6) != before_catalog):
            raise RuntimeError('The normal guarded opener did not preserve the restored logical catalog.')
        rows = restored.search(workspace, 'immutable')
        if (not rows or restored.copy(workspace, rows[0].ref, rows[0].revision,
                                      field='quote') != 'immutable'
                or sha256(restored.assets.resolve(source_data['asset']).read_bytes()).hexdigest()
                   != source_data['original_sha256']):
            raise RuntimeError('The restored A research lost its exact retained source or public copy.')
        passed('fresh_v5_restore_then_normal_v6_open')
        previous = Path(accepted['previous'])
        if (maintenance.inventory(previous / 'app') != old_inventory
                or read_bytes(previous / maintenance.OWNER, maintenance.MAX_MANIFEST) != old_owner
                or not (previous / 'maintenance/ResonanceSetup.exe').is_file()):
            raise RuntimeError('The committed transition did not retain complete immutable A recovery files.')
        passed('complete_previous_a_retained')
        # A real installed B now creates legitimate new-field data. The leaf
        # inverse is exercised under the actual maintenance owners, then the
        # terminal public recovery entry must preserve this accepted edit.
        # The source transaction suite separately proves pre-anchor refusal;
        # this native criterion does not simulate a later automatic rollback.
        _, edited_b = installed('set-new-edition', b_payload, b_digest,
                                'actual-B-adds-publication-edition', seed=seed_path)
        if edited_b.get('publication_edition') != NEW_EDITION:
            raise RuntimeError('Actual installed B did not retain its new publication edition.')
        changed_database = (data / 'library.sqlite').read_bytes()
        current_app = open_existing_library(data, _maintenance_schema=5)
        with locked(recovery, '.update.lock'), maintenance_entry._idle_library(current_app, lambda: False), \
                maintenance.installation_lease(root, exclusive=True):
            try:
                migration.inverse(current_app, committed['migration'])
            except TrustError as error:
                if 'publication-edition data' not in str(error):
                    raise
            else:
                raise RuntimeError('New publication-edition data was incorrectly dropped by the inverse.')
        if ((data / 'library.sqlite').read_bytes() != changed_database
                or _schema(data / 'library.sqlite') != 6 or anchor.load() != committed_anchor):
            raise RuntimeError('Refused inverse changed the actual V6 data or protected anchor.')
        same_original()
        passed('new_edition_refuses_inverse_without_data_loss')
        final_recovery = external('recover', 'external-recover-B6-with-new-edition')
        if (final_recovery['status'] != 'complete' or len(external_proofs) != 4
                or anchor.load() != committed_anchor
                or (data / 'library.sqlite').read_bytes() != changed_database):
            raise RuntimeError('Committed public recovery changed the accepted publication edition.')
        _, reopened_edit = installed('check-new-edition', b_payload, b_digest,
                                      'actual-B-reopens-new-edition', seed=seed_path)
        if reopened_edit.get('publication_edition') != NEW_EDITION:
            raise RuntimeError('Actual B cannot reopen its accepted publication edition.')
        passed('committed_recovery_preserves_new_edition')
        owned([root / 'unins000.exe', *common,
               '/LOG=' + str(report / 'uninstall-B-inno.log')],
              'uninstall-B-process', maximum=180)
        if ((root / 'app').exists() or standard.registry() is not None
                or any((menu / name).exists() for name in
                       ('Resonance.lnk', 'Repair Resonance.lnk', 'Uninstall Resonance.lnk'))
                or not previous.is_dir()):
            raise RuntimeError('Actual standard uninstall did not preserve the separate previous recovery program.')
        same_original()
        if _schema(data / 'library.sqlite') != 6 or (data / 'library.sqlite').read_bytes() != changed_database:
            raise RuntimeError('Actual uninstall changed the separate accepted V6 bibliography data.')
        verify_backup(accepted_backup, accepted['backup_sha256'])
        passed('actual_standard_uninstall')
        if tuple(completed) != CRITERIA:
            raise RuntimeError('The actual native transition did not complete every fixed criterion.')
        completed_operations = True
    except BaseException as error:
        original_error = error
        raise
    finally:
        identity_error = None
        try:
            current_package, current_paths, after = wrapper._host(owners)
            wrapper._loaded_origins(current_package, after['package'])
            if (current_package != package or current_paths != host_paths or after != host_before
                    or managed.sha_file(a_payload) != a_digest
                    or managed.sha_file(bootstrap) != bootstrap_digest):
                raise RuntimeError('The actual external host or reviewed native fixture changed during execution.')
            _write(report / 'external-host-identity.json', dict(
                schema='carr-academic-parent-host/1', status='PASS',
                host_sha256=host_digest, package_files=len(after['package']),
                source_and_installed_unchanged=True))
        except BaseException as error:
            identity_error = error
        if provisioned and completed_operations and original_error is None and identity_error is None:
            try:
                anchor.vault.delete(anchor.vault_reference, anchor.vault_binding)
                provisioned = False
            except BaseException as error:
                identity_error = error
        if provisioned:
            try:
                _write(report / 'retained-native-recovery.json', dict(
                    schema=1, status='ATTENTION', program=str(root), data=str(data),
                    recovery_work=str(recovery), reference=anchor.reference,
                    binding=anchor.binding, product=anchor.product, profile_id=anchor.profile_id,
                    protected_anchor='RETAINED_FOR_REVIEW', completed_criteria=completed))
            except BaseException as error:
                if identity_error is None:
                    identity_error = error
        if identity_error is not None:
            if original_error is not None:
                original_error.add_note('Additional native identity/cleanup failure: ' + str(identity_error))
            else:
                raise identity_error
    elapsed = _finished_elapsed(deadline)
    result = dict(
        schema='carr-managed-academic-native/1', status='PASS',
        checks=len(completed), check_names=list(completed),
        source_a=source_a, source_b=source_b,
        setup_a_sha256=record_a['setup_sha256'], setup_b_sha256=target_report['setup_sha256'],
        target_sha256=target_digest, source_a_wheel=a_source, source_b_wheel=b_source,
        actual_source_schema=5, actual_target_schema=6,
        original_data=source_data, complete_catalog=before_catalog,
        actual_inno='PASS', actual_windows_vault='PASS',
        rollback_fault='CONTROLLED_REFUSAL_AFTER_SUCCESSFUL_NATIVE_HEALTH',
        new_data_refusal_scope='ACTUAL_INVERSE_LEAF_UNDER_HELD_NATIVE_OWNERS',
        final_publication_edition=NEW_EDITION,
        external_maintenance_cli='PASS', external_host_identity='PASS',
        external_host_proofs=external_proofs, protected_fixture_cleanup='PASS',
        data_directory_retargeted=False,
        data_migration=migration.NAME, migration_entry_scope='EXPLICIT_V6_EXTERNAL_HOST',
        normal_installed_gui='SEPARATE_CURRENT_SCHEMA_GATE',
        unmodified_v5_client_accepts_v6_target='NOT_CLAIMED',
        production_publisher='NOT_CONFIGURED', authenticode='NOT_CLAIMED', nvda='NOT_RUN',
        owned_operation_deadline_seconds=OWNED_SECONDS,
        elapsed_seconds=elapsed)
    _write(report / 'managed-academic-migration.json', result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--setup-a', required=True, type=Path)
    parser.add_argument('--build-a', required=True, type=Path)
    parser.add_argument('--prepared-b', required=True, type=Path)
    parser.add_argument('--source-a', required=True)
    parser.add_argument('--source-b', required=True)
    parser.add_argument('--source-a-repository', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args(argv)
    result = probe(args.setup_a.absolute(), args.build_a.absolute(), args.prepared_b.absolute(),
                   args.source_a, args.source_b, args.source_a_repository.absolute(),
                   args.work.absolute(), args.report.absolute())
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
