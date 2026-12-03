"""Create an unsigned TUF target from an exact setup or native-free core.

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
import re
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
PORTABLE_TARGET = 'owner-local-update.zip'
MAX_TARGET = 2 * 1024**3


def _checked_source(prepared, expected_source_commit):
    raw = read_bytes(prepared / 'setup-build.json', 128 * 1024)
    value = builder.maintenance.verifier._decode_metadata(raw)
    if type(value) is not dict or value.get('source_commit') != expected_source_commit:
        raise ValueError('The compiled setup is not from the selected exact source commit.')
    manifest_raw = builder.maintenance.read(prepared / 'payload/bundle-manifest.json')
    if hashlib.sha256(manifest_raw).hexdigest() != value.get('bundle_manifest_sha256'):
        raise ValueError('The compiled setup payload manifest changed after its build.')
    manifest = builder.maintenance.verifier._decode_metadata(manifest_raw)
    if type(manifest) is not dict or type(manifest.get('files')) is not dict:
        raise ValueError('The compiled setup has no exact sealed payload inventory.')
    # Reuse the one existing rights gate. Flags alone do not hide a sealed
    # audio/, audio-runtime/ or native-runtime/ namespace.
    delivery._require_transferable_runtime_inventory(manifest)
    document = builder.maintenance.bundle(prepared / 'payload', value.get('bundle_manifest_sha256'))
    if document['source_commit'] != expected_source_commit:
        raise ValueError('The compiled setup payload has another source commit.')
    version = builder.application_version(prepared / 'payload')
    setup = prepared / 'compiled/ResonanceSetup.exe'
    receipt = validate_setup_receipt(setup, raw,
        source_commit=expected_source_commit, version=version)
    if builder.maintenance.sha(prepared / 'ResonanceSetup.iss') != receipt['template_sha256']:
        raise ValueError('The compiled setup template changed after its build.')
    if set((prepared / 'helpers').iterdir()) != {prepared / 'helpers' / name for name in receipt['maintenance_sha256']}:
        raise ValueError('The captured installer helper inventory changed.')
    for name, digest in receipt['maintenance_sha256'].items():
        if builder.maintenance.sha(prepared / 'helpers' / name) != digest:
            raise ValueError('The compiled setup helper bytes changed after its build.')
    return raw, receipt, setup


def _checked_portable_source(bundle, expected_source_commit):
    if not isinstance(expected_source_commit, str) or not re.fullmatch('[0-9a-f]{40}', expected_source_commit):
        raise ValueError('Expected source commit must be a full lowercase Git SHA.')
    raw = read_bytes(bundle / 'bundle-manifest.json', delivery.MAX_MANIFEST)
    installer = delivery._trusted_installer()
    manifest = installer._manifest(bundle, raw)
    if manifest.get('source_commit') != expected_source_commit:
        raise ValueError('The portable core is not from the selected exact source commit.')
    delivery._require_transferable_runtime_inventory(manifest)
    if (manifest.get('bundled_python') is not True
            or not delivery.LOCAL_NATIVE_SETUP_FILES.issubset(manifest['files'])
            or any(name.split('/', 1)[0].casefold() == '.venv' for name in manifest['files'])
            or len(manifest['files']) + 1 > delivery.MAX_FILES):
        raise ValueError('A complete native-free owner-local core is required.')
    if manifest.get('bundled_ocr') and delivery.SOURCES not in manifest['files']:
        raise ValueError('The OCR core must retain its corresponding-source archive.')
    installer.verify(bundle, manifest_bytes=raw)
    proof_raw = read_bytes(bundle / 'application-source.json', 16384)
    proof = installer._decode_metadata(proof_raw)
    wheels = [name for name in manifest['files']
              if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
    if (type(proof) is not dict or len(wheels) != 1
            or hashlib.sha256(proof_raw).hexdigest() != manifest['files'].get('application-source.json')
            or proof.get('source_commit') != expected_source_commit
            or proof.get('project_name') != 'universal-research-library'):
        raise ValueError('The portable core lacks its exact application source receipt.')
    wheel = bundle / wheels[0]
    wheel_raw = read_bytes(wheel, 32 * 1024**2)
    if hashlib.sha256(wheel_raw).hexdigest() != manifest['files'][wheels[0]]:
        raise ValueError('The portable application wheel changed during admission.')
    wheel_builder = _load('carr_portable_target_wheel_metadata', HERE.parent / 'build_windows_bundle.py')
    name, version, _ = wheel_builder.wheel_metadata(wheel, raw=wheel_raw)
    if (name != 'universal-research-library' or proof.get('project_version') != str(version)
            or proof.get('wheel_sha256') != manifest['files'][wheels[0]]):
        raise ValueError('The portable application version or wheel differs from its source receipt.')
    entries = {name: (bundle / name, digest, delivery._plain(bundle / name).st_size)
               for name, digest in manifest['files'].items()}
    entries['bundle-manifest.json'] = (raw, hashlib.sha256(raw).hexdigest(), len(raw))
    receipt = dict(application_version=str(version), bundle_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                   core_payload_files=len(manifest['files']))
    return raw, receipt, entries


def create_update_target(prepared, expected_source_commit, output, *, cancelled=lambda: False, portable=False):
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
    checked = _checked_portable_source if portable else _checked_source
    raw, receipt, payload = checked(prepared, expected_source_commit)
    entries = payload if portable else {
        'ResonanceSetup.exe': (payload, receipt['setup_sha256'], receipt['setup_bytes']),
        'setup-build.json': (raw, hashlib.sha256(raw).hexdigest(), len(raw)),
    }
    target_name = PORTABLE_TARGET if portable else TARGET
    if (any(size > delivery.MAX_FILE for _, _, size in entries.values())
            or sum(size + 256 + 2 * len(name.encode('utf-8'))
                   for name, (_, _, size) in entries.items()) + 4096 > MAX_TARGET):
        raise ValueError('The update target exceeds the default signed target byte budget.')
    parent_fd = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW) if os.name != 'nt' else None
    stage = identity = None
    try:
        delivery._unchanged_directories(parents)
        stage = Path(tempfile.mkdtemp(prefix='.carr-managed-target-', dir=output.parent))
        identity = delivery._identity(delivery._plain(stage, directory=True))
        with (stage / target_name).open('xb') as destination:
            with ZipFile(destination, 'w', compression=ZIP_STORED) as archive:
                for name, (source, expected, length) in sorted(entries.items()):
                    delivery._check(cancelled)
                    info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                    info.create_system, info.external_attr = 3, 0o100644 << 16
                    if type(source) is bytes:
                        archive.writestr(info, source)
                    else:
                        with archive.open(info, 'w', force_zip64=True) as target, delivery._file(source) as stream:
                            checksum, size = delivery._stream(stream, cancelled, destination=target, limit=length)
                        if (size, checksum) != (length, expected):
                            raise ValueError('The verified update payload changed while creating its target.')
            destination.flush()
            os.fsync(destination.fileno())
        # A digest of an opaque ZIP alone does not establish that its contents
        # are the admitted installer and receipt. Reuse the delivery verifier
        # for the exact member inventory, ZIP envelope and held-file identity.
        verified = delivery._verify_archive(stage / target_name,
            {name: digest for name, (_, digest, _) in entries.items()}, cancelled, prefix="")
        checksum, size = verified['sha256'], verified['bytes']
        if size > MAX_TARGET:
            raise ValueError('The update target exceeds the signed target byte budget.')
        target_stamp = verified['_verified_stamp']
        report = dict(schema=1, kind='unsigned-owner-local-update-target' if portable else 'unsigned-managed-update-target',
            source_commit=expected_source_commit,
            application_version=receipt['application_version'], target=target_name,
            bytes=size, sha256=checksum,
            bundle_manifest_sha256=receipt['bundle_manifest_sha256'],
            publisher_authority='NOT_PROVISIONED', native_update='NOT_RUN',
            audio_transfer_payload=False)
        if portable:
            report.update(core_payload_files=receipt['core_payload_files'], transferred_native_runtime=False)
        else:
            report.update(setup_sha256=receipt['setup_sha256'],
                setup_receipt_sha256=hashlib.sha256(raw).hexdigest(),
                managed_upgrade_protocol=receipt['managed_upgrade_protocol'])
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
        if checked(prepared, expected_source_commit)[0] != raw:
            raise ValueError('The compiled setup receipt changed before target publication.')
        delivery._unchanged_directories(parents)
        if (delivery._identity(delivery._plain(stage, directory=True)) != identity
                or {path.name for path in stage.iterdir()} != {target_name, 'target-build.json'}
                or delivery._stamp(delivery._plain(stage / target_name)) != target_stamp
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
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--prepared', type=Path, help='An exact compiled standard setup.')
    source.add_argument('--bundle', type=Path, help='A native-free owner-local core, including every sealed file.')
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    arguments = parser.parse_args(argv)
    print(json.dumps(create_update_target(arguments.bundle or arguments.prepared, arguments.source_commit,
        arguments.output, portable=arguments.bundle is not None), sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
