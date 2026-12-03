"""Create an unsigned TUF target from an exact locally compiled core setup.

This is not a publisher, signer, uploader or release qualification. The existing
delivery inventory gate still refuses owner-local audio/runtime payloads, even
inside an opaque installer. Independently configured TUF metadata must authorize
the resulting target before the application can admit an update.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from carr_library.security._files import read_bytes
from carr_library.security.managed_installation import validate_setup_receipt


HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


builder = _load('carr_managed_target_builder', HERE / 'build_setup.py')
delivery = _load('carr_managed_target_delivery', HERE.parent / 'create_delivery.py')
TARGET = 'managed-update.zip'
MAX_TARGET = 2 * 1024**3


NATIVE_HELPERS = ('local_native_bootstrap.py', 'local-native-target.json', 'local-native-runtime.json')
SELF_CACHE = 'Source: "{srcexe}"; DestDir: "{app}\\maintenance"; DestName: "ResonanceSetup.exe"; Flags: external ignoreversion; Check: CacheNeeded'


def _local_native_source(prepared, receipt, document, script_raw):
    """Reuse the trusted source plan; never import the proposed copied helper."""
    plan = receipt['local_native_preparation']
    helper = prepared / 'helpers'
    bridge = builder.load('resonance_managed_local_native_plan', HERE / 'local_native_bootstrap.py')
    bridge.validate_plan(prepared / 'payload', plan['core_manifest_sha256'],
        builder.maintenance.read(helper / 'local-native-target.json'), plan['target_manifest_sha256'],
        builder.maintenance.read(helper / 'local-native-runtime.json'), plan['native_manifest_sha256'])
    if (builder.maintenance.sha(helper / 'local_native_bootstrap.py') != plan['bootstrap_sha256']
            or builder.maintenance.sha(HERE / 'local_native_bootstrap.py') != plan['bootstrap_sha256']):
        raise ValueError('The captured local-native bootstrap differs from the trusted build source.')
    # Independently require the complete core and fixed helpers in the compiler
    # input. An opaque EXE plus a self-declared no-native flag is insufficient.
    expected = []
    for name in sorted({**document['files'], 'bundle-manifest.json': plan['core_manifest_sha256']}):
        relative = builder.maintenance.relative(name)
        destination = '{tmp}\\payload'
        if str(relative.parent) != '.':
            destination += '\\' + str(relative.parent).replace('/', '\\')
        expected.append('Source: ' + builder.quoted((prepared / 'payload').joinpath(*relative.parts)) +
                        '; DestDir: "' + destination + '"; Flags: dontcopy')
    for name in receipt['maintenance_sha256']:
        for destination, flags in (('{tmp}\\helpers', 'dontcopy'), ('{app}\\maintenance', 'ignoreversion')):
            expected.append('Source: ' + builder.quoted(helper / name) +
                            '; DestDir: "' + destination + '"; Flags: ' + flags)
    for name in NATIVE_HELPERS:
        expected.append('Source: ' + builder.quoted(helper / name) +
                        '; DestDir: "{tmp}\\helpers"; Flags: dontcopy')
    expected.append(SELF_CACHE)
    lines = script_raw.decode('utf-8-sig').splitlines()
    constants = {'BundleHash': plan['target_manifest_sha256'],
                 'CoreBundleHash': plan['core_manifest_sha256'],
                 'NativeManifestHash': plan['native_manifest_sha256'],
                 'NativeBootstrapHash': plan['bootstrap_sha256']}
    for name, checksum in constants.items():
        if sum(line.strip() == name + " = '" + checksum + "';" for line in lines) != 1:
            raise ValueError('The compiler input does not bind the exact local-native manifests and source.')
    if any(line.lstrip().startswith('#') for line in lines):
        raise ValueError('The captured local-native compiler input cannot add preprocessor sources.')
    sections = [index for index, line in enumerate(lines) if line.strip().casefold() == '[files]']
    if len(sections) != 1 or lines[sections[0]].strip() != '[Files]':
        raise ValueError('The local-native compiler input requires one exact Files section.')
    actual = []
    for line in lines[sections[0] + 1:]:
        stripped = line.strip()
        if stripped.startswith('[') and stripped.endswith(']'):
            break
        if stripped and not stripped.startswith(';'):
            actual.append(stripped)
    if len(actual) != len(expected) or sorted(actual) != sorted(expected):
        raise ValueError('The local-native setup must embed only its complete core and fixed text helpers.')


def _checked_source(prepared, expected_source_commit):
    raw = read_bytes(prepared / 'setup-build.json', 128 * 1024)
    value = builder.maintenance.verifier._decode_metadata(raw)
    if type(value) is not dict or value.get('source_commit') != expected_source_commit:
        raise ValueError('The compiled setup is not from the selected exact source commit.')
    manifest_raw = builder.maintenance.read(prepared / 'payload/bundle-manifest.json')
    plan = value.get('local_native_preparation')
    core_hash = (plan.get('core_manifest_sha256') if type(plan) is dict
                 else value.get('bundle_manifest_sha256'))
    if hashlib.sha256(manifest_raw).hexdigest() != core_hash:
        raise ValueError('The compiled setup payload manifest changed after its build.')
    manifest = builder.maintenance.verifier._decode_metadata(manifest_raw)
    if type(manifest) is not dict or type(manifest.get('files')) is not dict:
        raise ValueError('The compiled setup has no exact sealed payload inventory.')
    # Reuse the one existing rights gate. Flags alone do not hide a sealed
    # audio/, audio-runtime/ or native-runtime/ namespace.
    delivery._require_transferable_runtime_inventory(manifest)
    document = builder.maintenance.bundle(prepared / 'payload', core_hash)
    if document['source_commit'] != expected_source_commit:
        raise ValueError('The compiled setup payload has another source commit.')
    version = builder.application_version(prepared / 'payload')
    setup = prepared / 'compiled/ResonanceSetup.exe'
    receipt = validate_setup_receipt(setup, raw,
        source_commit=expected_source_commit, version=version)
    if builder.maintenance.sha(prepared / 'ResonanceSetup.iss') != receipt['template_sha256']:
        raise ValueError('The compiled setup template changed after its build.')
    names = set(receipt['maintenance_sha256'])
    if 'local_native_preparation' in receipt:
        names.update(NATIVE_HELPERS)
    if set((prepared / 'helpers').iterdir()) != {prepared / 'helpers' / name for name in names}:
        raise ValueError('The captured installer helper inventory changed.')
    for name, digest in receipt['maintenance_sha256'].items():
        if builder.maintenance.sha(prepared / 'helpers' / name) != digest:
            raise ValueError('The compiled setup helper bytes changed after its build.')
    if 'local_native_preparation' in receipt:
        script_raw = builder.maintenance.read(prepared / 'ResonanceSetup.iss', 2 * 1024**2)
        if hashlib.sha256(script_raw).hexdigest() != receipt['template_sha256']:
            raise ValueError('The local-native compiler input changed before capture verification.')
        _local_native_source(prepared, receipt, document, script_raw)
    return raw, receipt, setup


def create_update_target(prepared, expected_source_commit, output, *, cancelled=lambda: False):
    delivery._check(cancelled)
    # Keep both the compiler inputs and this transfer artifact outside Git.
    prepared = builder.outside_repository(prepared)
    output = builder.outside_repository(output)
    delivery._directories(prepared)
    parents = delivery._directories(output.parent)
    if output.is_relative_to(prepared) or prepared.is_relative_to(output):
        raise ValueError('The update target must be outside the compiled setup directory.')
    if os.path.lexists(output):
        raise FileExistsError('Choose a new update-target destination.')
    raw, receipt, setup = _checked_source(prepared, expected_source_commit)
    if receipt['setup_bytes'] + len(raw) + 4096 > MAX_TARGET:
        raise ValueError('The standard setup exceeds the default signed target byte budget.')
    parent_fd = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW) if os.name != 'nt' else None
    stage = identity = None
    try:
        delivery._unchanged_directories(parents)
        stage = Path(tempfile.mkdtemp(prefix='.carr-managed-target-', dir=output.parent))
        identity = delivery._identity(delivery._plain(stage, directory=True))
        with (stage / TARGET).open('xb') as destination:
            with ZipFile(destination, 'w', compression=ZIP_STORED) as archive:
                info = ZipInfo('ResonanceSetup.exe', (1980, 1, 1, 0, 0, 0))
                info.create_system, info.external_attr = 3, 0o100644 << 16
                with archive.open(info, 'w', force_zip64=True) as target, delivery._file(setup) as source:
                    checksum, size = delivery._stream(source, cancelled, destination=target,
                                                        limit=receipt['setup_bytes'])
                if (size, checksum) != (receipt['setup_bytes'], receipt['setup_sha256']):
                    raise ValueError('The standard setup changed while creating its target.')
                info = ZipInfo('setup-build.json', (1980, 1, 1, 0, 0, 0))
                info.create_system, info.external_attr = 3, 0o100644 << 16
                archive.writestr(info, raw)
            destination.flush()
            os.fsync(destination.fileno())
        # A digest of an opaque ZIP alone does not establish that its contents
        # are the admitted installer and receipt. Reuse the delivery verifier
        # for the exact member inventory, ZIP envelope and held-file identity.
        verified = delivery._verify_archive(stage / TARGET, {
            'ResonanceSetup.exe': receipt['setup_sha256'],
            'setup-build.json': hashlib.sha256(raw).hexdigest(),
        }, cancelled, prefix="")
        checksum, size = verified['sha256'], verified['bytes']
        if size > MAX_TARGET:
            raise ValueError('The update target exceeds the signed target byte budget.')
        target_stamp = verified['_verified_stamp']
        report = dict(schema=1, kind='unsigned-managed-update-target', source_commit=expected_source_commit,
            application_version=receipt['application_version'], target=TARGET,
            bytes=size, sha256=checksum, setup_sha256=receipt['setup_sha256'],
            setup_receipt_sha256=hashlib.sha256(raw).hexdigest(),
            bundle_manifest_sha256=receipt['bundle_manifest_sha256'],
            managed_upgrade_protocol=receipt['managed_upgrade_protocol'],
            publisher_authority='NOT_PROVISIONED', native_update='NOT_RUN',
            audio_transfer_payload=False)
        if 'local_native_preparation' in receipt:
            report['local_native_preparation'] = receipt['local_native_preparation']
            report['native_supplement_transfer_payload'] = False
        report_path = stage / 'target-build.json'
        report_raw = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
        with report_path.open('xb') as stream:
            stream.write(report_raw)
            stream.flush()
            os.fsync(stream.fileno())
        with delivery._file(report_path) as stream:
            if stream.read(len(report_raw) + 1) != report_raw:
                raise ValueError('The update target build report changed before publication.')
            report_stamp = delivery._stamp(os.fstat(stream.fileno()))
        delivery._check(cancelled)
        if _checked_source(prepared, expected_source_commit)[0] != raw:
            raise ValueError('The compiled setup receipt changed before target publication.')
        delivery._unchanged_directories(parents)
        if (delivery._identity(delivery._plain(stage, directory=True)) != identity
                or {path.name for path in stage.iterdir()} != {TARGET, 'target-build.json'}
                or delivery._stamp(delivery._plain(stage / TARGET)) != target_stamp
                or delivery._stamp(delivery._plain(stage / 'target-build.json')) != report_stamp):
            raise ValueError('The update target staging inventory changed.')
        delivery._check(cancelled)
        delivery._publish(stage, output, parent_fd)
        stage = None
        return report
    finally:
        try:
            if stage is not None and identity is not None:
                delivery._cleanup(stage, identity, parent_fd)
        finally:
            if parent_fd is not None:
                os.close(parent_fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepared', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    arguments = parser.parse_args(argv)
    print(json.dumps(create_update_target(arguments.prepared, arguments.source_commit,
                                          arguments.output), sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
