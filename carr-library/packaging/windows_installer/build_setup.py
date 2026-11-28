"""Build a source-bound, unsigned per-user setup from an existing pristine bundle.

The Inno toolchain is installed separately from its pinned official artifact.
Output and copied payload must be outside all Git worktrees. No download, upload,
publication, signing or runtime dependency resolution occurs in this helper.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


maintenance = load('resonance_setup_maintenance_build', HERE / 'maintenance.py')


def outside_repository(path):
    path = Path(path).absolute()
    for parent in (path, *path.parents):
        if os.path.lexists(parent / '.git'):
            raise ValueError('Installer binaries and copied bundles must remain outside Git worktrees.')
    return path


def quoted(value):
    value = str(value)
    if '\n' in value or '\r' in value or '\x00' in value:
        raise ValueError('Invalid Inno compiler path.')
    return '"' + value.replace('"', '""').replace('{', '{{') + '"'


def pascal(value):
    return "'" + str(value).replace("'", "''") + "'"


def application_version(bundle):
    wheels = sorted((bundle / 'wheelhouse').glob('universal_research_library-*.whl'))
    if len(wheels) != 1:
        raise ValueError('The bundle needs exactly one application wheel.')
    with ZipFile(wheels[0]) as archive:
        metadata = [name for name in archive.namelist() if name.endswith('.dist-info/METADATA')]
        if len(metadata) != 1:
            raise ValueError('Ambiguous application wheel metadata.')
        from email.parser import BytesParser
        record = BytesParser().parsebytes(archive.read(metadata[0]))
        version = record['Version']
        if not isinstance(version, str) or not re.fullmatch(r'[0-9]+(?:\.[0-9]+){1,3}(?:[a-z0-9.]*)?', version):
            raise ValueError('Unsupported application version for standard setup.')
        for name in ('installation_lease.py', '__main__.py'):
            if archive.read('carr_library/' + name) != (ROOT / 'src/carr_library' / name).read_bytes():
                raise ValueError('Application wheel lacks the current managed installation lease: ' + name)
    return version


def prepare(bundle: Path, output: Path, *, manifest_sha256: str, installed_bundle=False):
    bundle = Path(bundle).absolute()
    document = maintenance.bundle(bundle, manifest_sha256, allow_installed=installed_bundle)
    version = application_version(bundle)
    output = outside_repository(output)
    maintenance.plain(output.parent, directory=True)
    output.mkdir(exist_ok=False)
    payload = output / 'payload'
    payload.mkdir()
    for name in sorted({**document['files'], 'bundle-manifest.json': manifest_sha256}):
        relative = maintenance.relative(name)
        target = payload.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(bundle.joinpath(*relative.parts), target)
    maintenance.bundle(payload, manifest_sha256)
    helper = output / 'helpers'
    helper.mkdir()
    originals = dict(maintenance.HELPERS)
    for name, source in originals.items():
        shutil.copyfile(source, helper / name)
    files, bootstrap = [], []
    for name in sorted({**document['files'], 'bundle-manifest.json': manifest_sha256}):
        relative = PurePosixPath(name)
        destination = '{tmp}\\payload'
        if str(relative.parent) != '.':
            destination += '\\' + str(relative.parent).replace('/', '\\')
        files.append('Source: ' + quoted(payload.joinpath(*relative.parts)) + '; DestDir: "' + destination + '"; Flags: dontcopy')
        if name.startswith('runtime/'):
            windows_name = name.replace('/', '\\')
            bootstrap.append('  CopyVerified(ExpandConstant(' + pascal('{app}\\app\\' + windows_name) + '), Bootstrap + ' + pascal('\\payload\\' + windows_name) + ', ' + pascal(document['files'][name]) + ');')
    for name in originals:
        files.append('Source: ' + quoted(helper / name) + '; DestDir: "{tmp}\\helpers"; Flags: dontcopy')
        files.append('Source: ' + quoted(helper / name) + '; DestDir: "{app}\\maintenance"; Flags: ignoreversion')
        bootstrap.append('  CopyVerified(ExpandConstant(' + pascal('{app}\\maintenance\\' + name) + '), Bootstrap + ' + pascal('\\helpers\\' + name) + ', ' + pascal(maintenance.sha(helper / name)) + ');')
    template = (HERE / 'setup.iss.in').read_text(encoding='utf-8')
    replacements = {'VERSION': version, 'OUTPUT': str(output / 'compiled'),
                    'BUNDLE_HASH': manifest_sha256, 'FILES': '\n'.join(files),
                    'UNINSTALL_BOOTSTRAP': '\n'.join(bootstrap)}
    # OutputDir is a raw directive, not Pascal; restrict rather than interpret
    # arbitrary preprocessor/constant syntax in an operator-supplied path.
    if any(c in replacements['OUTPUT'] for c in '\n\r{};"'):
        raise ValueError('Choose a build output path without Inno metacharacters.')
    for key, value in replacements.items():
        token = '@@' + key + '@@'
        if template.count(token) != 1:
            raise ValueError('Unexpected installer template contract: ' + key)
        template = template.replace(token, value)
    if '@@' in template:
        raise ValueError('An installer template field was not filled.')
    (output / 'ResonanceSetup.iss').write_text(template, encoding='utf-8-sig')
    record = dict(schema=1, status='SOURCE_PREPARED', source_commit=document['source_commit'],
                  bundle_manifest_sha256=manifest_sha256, application_version=version,
                  template_sha256=maintenance.sha(output / 'ResonanceSetup.iss'),
                  maintenance_sha256={name: maintenance.sha(helper / name) for name in originals},
                  release_status='unsigned-private-candidate', authenticode_verified=False,
                  windows_installation_verified=False, nvda_verified=False)
    (output / 'setup-build.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    return record


def compile_setup(output, *, iscc, toolchain_receipt):
    output, iscc = outside_repository(output), Path(iscc).absolute()
    lock = json.loads((HERE / 'toolchain.lock.json').read_text(encoding='utf-8'))
    receipt = json.loads(maintenance.read(Path(toolchain_receipt), 64 * 1024), object_pairs_hook=maintenance.unique)
    if (receipt.get('schema') != 1 or receipt.get('version') != lock['version']
            or receipt.get('archive_sha256') != lock['sha256']
            or receipt.get('iscc_sha256') != maintenance.sha(iscc)):
        raise ValueError('The compiler does not match its pinned installation receipt.')
    if os.name != 'nt':
        raise RuntimeError('Actual Inno compilation requires Windows.')
    subprocess.run([str(iscc), '/Qp', str(output / 'ResonanceSetup.iss')], check=True,
                   cwd=output, timeout=900, stdin=subprocess.DEVNULL)
    result = output / 'compiled/ResonanceSetup.exe'
    checksum = maintenance.sha(result)
    record = json.loads((output / 'setup-build.json').read_text(encoding='utf-8'))
    record.update(status='BUILT_NOT_INSTALLED', setup_sha256=checksum, setup_bytes=result.stat().st_size,
                  toolchain=receipt)
    (output / 'setup-build.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    return record



def _managed_zip_info(name, size=0):
    info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.compress_type = ZIP_DEFLATED
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    info.file_size = size
    return info


def _managed_member(archive, destination, name, source, checksum, maximum):
    before = maintenance.plain(source)
    identity = lambda info: (info.st_dev, info.st_ino, info.st_size,
                             info.st_mtime_ns, info.st_ctime_ns)
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
    with os.fdopen(os.open(source, flags), 'rb') as reader:
        if identity(os.fstat(reader.fileno())) != identity(before):
            raise ValueError('Managed target input changed while opening.')
        digest, copied = hashlib.sha256(), 0
        with archive.open(_managed_zip_info(name, before.st_size), 'w') as writer:
            while block := reader.read(min(65536, before.st_size + 1 - copied)):
                copied += len(block)
                if copied > before.st_size:
                    raise ValueError('Managed target input grew during packaging.')
                digest.update(block)
                writer.write(block)
                if destination.tell() > maximum:
                    raise ValueError('Managed target exceeds its compressed-byte budget.')
        after = os.fstat(reader.fileno())
    if (copied != before.st_size or digest.hexdigest() != checksum
            or identity(after) != identity(before)
            or identity(maintenance.plain(source)) != identity(before)):
        raise ValueError('Managed target input changed during packaging.')


def package_managed_setup(output, target, *, product, channel, build, data_schema,
                          max_package_bytes=2 * 1024**3,
                          max_unpacked_bytes=4 * 1024**3, max_files=50000):
    """Create the fixed unsigned TUF target from one completed setup build.

    This producer does not sign metadata, provision installed state, install
    bytes or grant VerifiedPackage authority. The existing TUF client remains
    the only incoming-package admission path.
    """
    for value in (product, channel):
        if type(value) is not str or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,127}', value):
            raise ValueError('A bounded managed product and channel are required.')
    if (type(build) is not int or not 0 < build <= 2**53 - 1
            or type(data_schema) is not int or not 0 < data_schema <= 2**53 - 1):
        raise ValueError('A positive explicit managed build and data schema are required.')
    if (type(max_package_bytes) is not int or not 0 < max_package_bytes <= 16 * 1024**3
            or type(max_unpacked_bytes) is not int or not 0 < max_unpacked_bytes <= 32 * 1024**3
            or type(max_files) is not int or not 1 <= max_files <= 100000):
        raise ValueError('Invalid managed target resource budgets.')
    output, target = outside_repository(output), outside_repository(target)
    maintenance.plain(output, directory=True)
    maintenance.plain(target.parent, directory=True)
    payload, helpers = output / 'payload', output / 'helpers'
    if any(target.is_relative_to(root) for root in (payload, helpers, output / 'compiled')):
        raise ValueError('The managed target must remain outside its captured input directories.')
    if os.path.lexists(target):
        raise FileExistsError('A managed target is published only to a new file.')
    record = json.loads(maintenance.read(output / 'setup-build.json', 64 * 1024),
                        object_pairs_hook=maintenance.unique)
    if (type(record) is not dict or type(record.get('schema')) is not int
            or record['schema'] != 1 or record.get('status') != 'BUILT_NOT_INSTALLED'
            or record.get('release_status') != 'unsigned-private-candidate'
            or record.get('authenticode_verified') is not False
            or record.get('windows_installation_verified') is not False
            or record.get('nvda_verified') is not False):
        raise ValueError('A completed unsigned setup build receipt is required.')
    expected = maintenance.digest(record['bundle_manifest_sha256'])
    bundle = maintenance.bundle(payload, expected)
    raw_bundle = maintenance.read(payload / 'bundle-manifest.json', 16 * 1024**2)
    version = application_version(payload)
    if (record.get('source_commit') != bundle['source_commit']
            or record.get('application_version') != version
            or maintenance.sha(output / 'ResonanceSetup.iss') != record.get('template_sha256')):
        raise ValueError('Managed setup build provenance changed.')
    fixed_helpers = ('maintenance.py', 'installation_lease.py', 'bundle_verifier.py', 'windows_process.py')
    helper_hashes = record.get('maintenance_sha256')
    if type(helper_hashes) is not dict or set(helper_hashes) != set(fixed_helpers):
        raise ValueError('Managed target requires the exact four captured helper files.')
    current_helpers, _ = maintenance.inventory(helpers)
    if current_helpers != helper_hashes:
        raise ValueError('Captured managed helper files changed or contain undeclared files.')
    setup = output / 'compiled/ResonanceSetup.exe'
    setup_info = maintenance.plain(setup)
    if (type(record.get('setup_bytes')) is not int or not 0 < record['setup_bytes'] <= max_unpacked_bytes
            or setup_info.st_size != record['setup_bytes']
            or maintenance.sha(setup) != maintenance.digest(record['setup_sha256'])):
        raise ValueError('The compiled managed setup changed.')
    reserved = {'.venv', 'portable-update.ini', 'managed-install.ini', 'owned-files.json',
                'installation.lease', 'bootstrap-owner.json'}
    members = {'bundle/bundle-manifest.json': (payload / 'bundle-manifest.json', expected),
               'ResonanceSetup.exe': (setup, record['setup_sha256'])}
    for name, checksum in bundle['files'].items():
        relative = maintenance.relative(name)
        if relative.parts[0].casefold() in reserved or name == 'bundle-manifest.json':
            raise ValueError('Managed target payload must not contain installation state.')
        members['bundle/' + name] = (payload.joinpath(*relative.parts), maintenance.digest(checksum))
    for name in fixed_helpers:
        members['helpers/' + name] = (helpers / name, maintenance.digest(helper_hashes[name]))
    if len(members) + 1 > max_files:
        raise ValueError('Managed target exceeds its file-count budget.')
    metadata = dict(schema=1, kind='carr-managed-setup', product=product, channel=channel,
                    version=version, build=build, source_commit=bundle['source_commit'],
                    data_schema=data_schema, bundle_manifest_sha256=expected,
                    setup_sha256=record['setup_sha256'], setup_bytes=record['setup_bytes'],
                    helpers=helper_hashes)
    raw = (json.dumps(metadata, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode('utf-8')
    if len(raw) > 16384 or hashlib.sha256(raw_bundle).hexdigest() != expected:
        raise ValueError('Managed target metadata exceeds its bound or changed.')
    unpacked = len(raw) + sum(maintenance.plain(source).st_size for source, _ in members.values())
    if unpacked > max_unpacked_bytes:
        raise ValueError('Managed target exceeds its unpacked-byte budget.')
    # Include a conservative ZIP64-extra allowance before allocating directory
    # records; the reader permits at most sixteen MiB of central directory.
    if sum(46 + len(name.encode('utf-8')) + 28 for name in (*members, 'managed-setup.json')) > 16 * 1024**2:
        raise ValueError('Managed target central directory exceeds its byte budget.')
    if shutil.disk_usage(target.parent).free < min(unpacked, max_package_bytes) + 16 * 1024**2:
        raise ValueError('Not enough free space to package the managed target.')
    created = None
    try:
        with target.open('xb') as destination:
            created = os.fstat(destination.fileno())
            with ZipFile(destination, 'w', compression=ZIP_DEFLATED, compresslevel=6) as archive:
                archive.writestr(_managed_zip_info('managed-setup.json', len(raw)), raw)
                for name, (source, checksum) in sorted(members.items()):
                    _managed_member(archive, destination, name, source, checksum, max_package_bytes)
            if destination.tell() > max_package_bytes:
                raise ValueError('Managed target exceeds its compressed-byte budget.')
            destination.flush()
            os.fsync(destination.fileno())
        info = maintenance.plain(target)
        if (info.st_dev, info.st_ino) != (created.st_dev, created.st_ino):
            raise ValueError('Managed target publication identity changed.')
        checksum = maintenance.sha(target)
    except BaseException:
        # Remove only this invocation's newly created output; existing files
        # and every captured input remain untouched on a failed package build.
        if created is not None:
            try:
                current = target.lstat()
                if (current.st_dev, current.st_ino) == (created.st_dev, created.st_ino):
                    target.unlink()
            except OSError:
                pass
        raise
    return dict(status='UNSIGNED_TARGET_PREPARED', target=str(target), bytes=info.st_size,
                sha256=checksum, manifest=metadata, file_count=len(members) + 1,
                unpacked_bytes=unpacked, tuf_authenticated=False, installed=False,
                release_status='unsigned-private-candidate')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--bundle-manifest-sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--iscc', type=Path)
    parser.add_argument('--toolchain-receipt', type=Path)
    parser.add_argument('--installed-bundle', action='store_true',
                        help='Capture only sealed bundle files; do not copy its existing .venv.')
    parser.add_argument('--managed-target', type=Path,
                        help='Also create the complete unsigned managed-update ZIP after compilation.')
    parser.add_argument('--managed-product')
    parser.add_argument('--managed-channel')
    parser.add_argument('--managed-build', type=int)
    parser.add_argument('--managed-data-schema', type=int)
    args = parser.parse_args()
    selected = (args.managed_target, args.managed_product, args.managed_channel,
                args.managed_build, args.managed_data_schema)
    if any(value is not None for value in selected) and not (
            all(value is not None for value in selected) and args.iscc and args.toolchain_receipt):
        parser.error('Managed packaging requires all explicit identity options and the pinned compiler/receipt.')
    if bool(args.iscc) != bool(args.toolchain_receipt):
        parser.error('Supply both the pinned compiler and its receipt, or prepare source only.')
    result = prepare(args.bundle, args.output, manifest_sha256=args.bundle_manifest_sha256,
                     installed_bundle=args.installed_bundle)
    if args.iscc:
        result = compile_setup(args.output, iscc=args.iscc, toolchain_receipt=args.toolchain_receipt)
    if args.managed_target is not None:
        target = package_managed_setup(args.output, args.managed_target,
            product=args.managed_product, channel=args.managed_channel,
            build=args.managed_build, data_schema=args.managed_data_schema)
        result = dict(result, managed_target=target)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
