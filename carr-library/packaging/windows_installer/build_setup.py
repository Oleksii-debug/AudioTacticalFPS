"""Build a source-bound per-user setup from an existing pristine bundle.

Unsigned diagnostic builds remain the default. An explicit public signing
profile enables native Windows Authenticode with the operator's existing
certificate; signing and timestamp access happen only during compilation.
Output stays outside Git. No key creation, upload, publisher provisioning or
runtime dependency resolution occurs here.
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
import subprocess
import sys
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


maintenance = load('resonance_setup_maintenance_build', HERE / 'maintenance.py')
authenticode = load('resonance_setup_authenticode_build', HERE / 'authenticode.py')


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


def _verify_signed_launcher(bundle, source_commit, profile, profile_path):
    """Reuse source-bound launcher admission before copying or sealing anything."""
    builder = load('resonance_signed_launcher_admission', ROOT / 'packaging/build_windows_bundle.py')
    _, raw = builder.verify_native_launcher(
        bundle, source_commit, receipt_name='native-launcher-build.json',
        launcher_signing_profile=profile_path)
    receipt = json.loads(raw, object_pairs_hook=maintenance.unique)
    if (type(receipt) is not dict or receipt.get('schema') != 2
            or receipt.get('release_status') != 'authenticode-verified-candidate'
            or type(receipt.get('authenticode')) is not dict
            or receipt['authenticode'].get('profile') != authenticode.public_profile(profile)):
        raise ValueError('Signed setup requires the selected publisher on its source-bound launcher.')


def prepare(bundle: Path, output: Path, *, manifest_sha256: str, installed_bundle=False,
            signing_profile=None):
    profile = authenticode.load_profile(signing_profile) if signing_profile is not None else None
    if profile is not None:
        # Missing/mismatched explicit tool input refuses before output allocation.
        with authenticode.verified_tool(profile):
            pass
    bundle = Path(bundle).absolute()
    document = maintenance.bundle(bundle, manifest_sha256, allow_installed=installed_bundle)
    if profile is not None:
        _verify_signed_launcher(bundle, document['source_commit'], profile, signing_profile)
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
        # Preserve the source timestamps used by sealed Python bytecode.
        shutil.copy2(bundle.joinpath(*relative.parts), target)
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
                    'UNINSTALL_BOOTSTRAP': '\n'.join(bootstrap),
                    'SIGNING': authenticode.directives(output) if profile is not None else ''}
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
                  managed_upgrade_protocol=maintenance.upgrade_protocol.PROOF_SCHEMA,
                  template_sha256=maintenance.sha(output / 'ResonanceSetup.iss'),
                  maintenance_sha256={name: maintenance.sha(helper / name) for name in originals},
                  release_status='unsigned-private-candidate', authenticode_verified=False,
                  windows_installation_verified=False, nvda_verified=False)
    if profile is not None:
        (output / 'signed-uninstallers').mkdir()
        (output / 'signing-profile.json').write_text(
            json.dumps(profile, indent=2) + '\n', encoding='utf-8')
        record.update(schema=2, release_status='authenticode-pending',
                      authenticode=dict(schema=1, profile=authenticode.public_profile(profile),
                                        setup=None, uninstaller_signing='NOT_RUN'))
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
    record = json.loads(maintenance.read(output / 'setup-build.json', 128 * 1024),
                        object_pairs_hook=maintenance.unique)
    signed = record.get('schema') == 2
    profile, arguments = None, []
    if signed:
        profile = authenticode.load_profile(output / 'signing-profile.json')
        if (record.get('status') != 'SOURCE_PREPARED'
                or record.get('release_status') != 'authenticode-pending'
                or record.get('authenticode_verified') is not False
                or record.get('authenticode') != dict(
                    schema=1, profile=authenticode.public_profile(profile),
                    setup=None, uninstaller_signing='NOT_RUN')
                or record.get('template_sha256') != maintenance.sha(output / 'ResonanceSetup.iss')):
            raise ValueError('The prepared signed-build inputs changed.')
        cache = output / 'signed-uninstallers'
        maintenance.plain(cache, directory=True)
        if any(cache.iterdir()) or os.path.lexists(output / 'compiled'):
            raise ValueError('Use a new signed build directory; no prior executable or signature is reused.')
        arguments = authenticode.compiler_arguments(profile)
    command = [str(iscc), '/Qp', *arguments, str(output / 'ResonanceSetup.iss')]
    if signed:
        with authenticode.verified_tool(profile):
            authenticode.run_owned(command, cwd=output, timeout=900, max_output=8 * 1024**2)
    else:
        subprocess.run(command, check=True, cwd=output, timeout=900, stdin=subprocess.DEVNULL)
    result = output / 'compiled/ResonanceSetup.exe'
    if signed:
        # Both Inno SignTool directives completed for setup and its uninstaller.
        # Independently verify the final setup and keep its bytes held through
        # the atomic receipt write; failed/warning verification leaves pending.
        with authenticode.verified_signature(result, profile) as signature:
            record.update(status='BUILT_NOT_INSTALLED', setup_sha256=signature['sha256'],
                          setup_bytes=signature['bytes'], toolchain=receipt,
                          release_status='authenticode-verified-candidate',
                          authenticode_verified=True,
                          authenticode=dict(schema=1, profile=authenticode.public_profile(profile),
                                            setup=signature, uninstaller_signing='INNO_SIGN_AND_VERIFY'))
            maintenance.write(output / 'setup-build.json',
                              (json.dumps(record, indent=2) + '\n').encode('utf-8'))
    else:
        checksum = maintenance.sha(result)
        record.update(status='BUILT_NOT_INSTALLED', setup_sha256=checksum, setup_bytes=result.stat().st_size,
                      toolchain=receipt)
        (output / 'setup-build.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--bundle-manifest-sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--iscc', type=Path)
    parser.add_argument('--toolchain-receipt', type=Path)
    parser.add_argument('--installed-bundle', action='store_true',
                        help='Capture only sealed bundle files; do not copy its existing .venv.')
    parser.add_argument('--signing-profile', type=Path,
                        help='Explicit public SDK/certificate/timestamp profile; no key or password.')
    args = parser.parse_args(argv)
    if bool(args.iscc) != bool(args.toolchain_receipt):
        parser.error('Supply both the pinned compiler and its receipt, or prepare source only.')
    result = prepare(args.bundle, args.output, manifest_sha256=args.bundle_manifest_sha256,
                     installed_bundle=args.installed_bundle, signing_profile=args.signing_profile)
    if args.iscc:
        result = compile_setup(args.output, iscc=args.iscc, toolchain_receipt=args.toolchain_receipt)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
