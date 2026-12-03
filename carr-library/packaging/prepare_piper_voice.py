"""Prepare the exact public Ukrainian Piper runtime without executing it.

Only the accompanying fixed source lock is accepted. The complete ZIP is
verified before extraction; all retained files receive manifest SHA-256 pins.
This helper uses the product's existing local-model manifest and publication.
"""
from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import stat
import struct
import sys
import tempfile
import zipfile

HERE = Path(__file__).absolute().parent
LOCK_SHA256 = '3f0282878db14d2703b27987affacc7beda8ec1b43bf319daae27b89e7e66c9d'
MAX_LOCK_BYTES = 16 * 1024
MANIFEST_NAME = 'manifest.json'

# Source checkout support; installed -I execution uses the installed package.
if (HERE.parent / 'src' / 'carr_library').is_dir():
    sys.path.insert(0, str(HERE.parent / 'src'))

from carr_library.audio.jobs import checked_directory, verified_reader
from carr_library.audio.model_manifest import LocalModelManifest, digest_file, local_path
from carr_library.file_publication import publish_directory_no_replace


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('The Ukrainian voice source lock has a duplicate field.')
        result[key] = value
    return result


def inputs():
    path = HERE / 'piper-windows.lock.json'
    with verified_reader(path) as stream:
        size = os.fstat(stream.fileno()).st_size
        if not 0 < size <= MAX_LOCK_BYTES:
            raise ValueError('The Ukrainian voice source lock exceeds its byte budget.')
        raw = stream.read(MAX_LOCK_BYTES + 1)
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != LOCK_SHA256:
        raise ValueError('The Ukrainian voice source lock differs from the reviewed inputs.')
    value = json.loads(raw, object_pairs_hook=_unique)
    if type(value) is not dict or value.get('schema_version') != 1:
        raise ValueError('Unsupported Ukrainian voice source lock.')
    return value


def _read_locked(path, expected):
    with verified_reader(path) as stream:
        if os.fstat(stream.fileno()).st_size != expected['bytes']:
            raise ValueError('Pinned input size mismatch: ' + expected['name'])
        raw = stream.read(expected['bytes'] + 1)
    if len(raw) != expected['bytes'] or hashlib.sha256(raw).hexdigest() != expected['sha256']:
        raise ValueError('Pinned input SHA-256 mismatch: ' + expected['name'])
    return raw


def _copy_locked(path, destination, expected):
    with verified_reader(path) as source, destination.open('xb') as output:
        if os.fstat(source.fileno()).st_size != expected['bytes']:
            raise ValueError('Pinned input size mismatch: ' + expected['name'])
        checksum, size = hashlib.sha256(), 0
        while block := source.read(min(1024 * 1024, expected['bytes'] - size + 1)):
            size += len(block)
            if size > expected['bytes']:
                raise ValueError('Pinned input exceeded its byte count: ' + expected['name'])
            checksum.update(block)
            output.write(block)
        if size != expected['bytes'] or checksum.hexdigest() != expected['sha256']:
            raise ValueError('Pinned input SHA-256 mismatch: ' + expected['name'])
        output.flush()
        os.fsync(output.fileno())


def _extract(raw, stage, plan):
    archive = plan['archive']
    with zipfile.ZipFile(BytesIO(raw)) as zipped:
        members = zipped.infolist()
        regular = [item for item in members if not item.is_dir()]
        if (len(members) != archive['entries'] or len(regular) != archive['regular_files']
                or sum(item.file_size for item in regular) != archive['unpacked_bytes']):
            raise ValueError('The pinned runtime archive has an unexpected layout.')
        seen = set()
        for item in members:
            relative = PurePosixPath(item.filename)
            if (not relative.parts or relative.parts[0] != archive['package_root']
                    or relative.is_absolute() or '..' in relative.parts
                    or '\\' in item.filename or ':' in item.filename
                    or item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16)):
                raise ValueError('The pinned archive contains an unsupported member.')
            parts = relative.parts[1:]
            if not parts:
                if item.is_dir():
                    continue
                raise ValueError('A runtime file cannot be its archive root.')
            name = PurePosixPath(*parts).as_posix()
            if name.casefold() in seen:
                raise ValueError('The runtime archive has colliding member names.')
            seen.add(name.casefold())
            destination = stage.joinpath(*parts)
            if item.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            size = 0
            with zipped.open(item) as source, destination.open('xb') as output:
                while block := source.read(min(1024 * 1024, item.file_size - size + 1)):
                    size += len(block)
                    if size > item.file_size:
                        raise ValueError('An archive member exceeded its declared byte count.')
                    output.write(block)
                if size != item.file_size:
                    raise ValueError('An archive member is incomplete.')
                output.flush()
                os.fsync(output.fileno())


def check_native_dependencies(bundle_root):
    """Reuse the installed core's admitted private or System32 prerequisite route.

    The fixed bootstrap is read as bounded, inventory-pinned bytes before any
    code is executed. Its existing System32-only loader remains the authority;
    this setup never searches PATH or downloads/copies system Microsoft DLLs.
    """
    from carr_library import native_runtime

    root = local_path(bundle_root)
    runtime, outer_digest = native_runtime._bundle_admission(root)
    if outer_digest is None:
        raise ValueError('An admitted application bundle is required for voice dependencies.')
    native_runtime._check_host(root)
    if runtime is not None:
        return {'method': 'existing-verified-private-runtime'}
    if sys.platform != 'win32' or struct.calcsize('P') != 8:
        raise ValueError('System32 voice prerequisites require the installed Windows x64 application.')
    outer, captured_digest = native_runtime._read_snapshot(root / 'bundle-manifest.json')
    if captured_digest != outer_digest:
        raise ValueError('The application inventory changed before checking voice dependencies.')
    name = 'install_windows.py'
    path = root / name
    expected = outer['files'].get(name)
    if type(expected) is not str or len(expected) != 64:
        raise ValueError('The installed application has no inventoried system prerequisite verifier.')
    raw = native_runtime._read_bytes(path, 128 * 1024)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('The installed prerequisite verifier changed. Repair Resonance before adding voices.')
    namespace = {'__name__': 'carr_ukrainian_voice_system_prerequisites', '__file__': str(path)}
    previous_bytecode = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        exec(compile(raw, str(path), 'exec'), namespace)
    finally:
        sys.dont_write_bytecode = previous_bytecode
    probe = namespace.get('_system_runtime_errors')
    if not callable(probe) or type(namespace.get('_VC_REDIST_X64')) is not str:
        raise ValueError('Install the current application package with its system prerequisite verifier.')
    names = sorted(set(native_runtime.DLLS) | set(native_runtime.HOST_DLLS))
    failures = probe(names)
    if failures:
        raise RuntimeError(
            'Для голосів потрібен Microsoft Visual C++ v14 (x64). Недоступні системні бібліотеки: '
            + ', '.join(failures) + '. Установіть або відновіть компонент: '
            + namespace['_VC_REDIST_X64'] +
            ' Потім повторіть SetupUkrainianVoices.cmd. Реєстрацію голосів не змінено.\n'
            'Ukrainian voices require the system Microsoft Visual C++ v14 (x64) runtime. '
            'Install or repair it using the Microsoft link above, then retry SetupUkrainianVoices.cmd.')
    if (native_runtime._bundle_admission(root) != (None, outer_digest)
            or hashlib.sha256(native_runtime._read_bytes(path, 128 * 1024)).hexdigest() != expected):
        raise ValueError('The installed prerequisite authority changed during the voice check.')
    native_runtime._check_host(root)
    return {'method': 'existing-system32-runtime', 'dlls': names,
            'bootstrap_sha256': expected, 'bundle_manifest_sha256': outer_digest,
            'copied_system_dlls': False}


def _copy_native_dependencies(bundle_root, stage):
    """Use verified private DLL copies or the admitted standard System32 route.

    AddDllDirectory applies to the host process, not to an external piper.exe.
    Local copies beside piper.exe let the Windows child resolve its reviewed
    runtime without depending on ambient PATH or a system VC installation.
    """
    from carr_library import native_runtime

    root = local_path(bundle_root)
    runtime, outer_digest = native_runtime._bundle_admission(root)
    if runtime is None:
        return check_native_dependencies(root)
    native_runtime._check_host(root)
    native_report, native_files = native_runtime._verify_native_runtime(runtime)
    outer, captured_digest = native_runtime._read_snapshot(root / 'bundle-manifest.json')
    if captured_digest != outer_digest:
        raise ValueError('The native installation changed before the voice dependency copy.')
    notices = stage / 'native-notices'
    notices.mkdir()

    def copy(source, destination, expected_sha, name):
        destination.parent.mkdir(parents=True, exist_ok=True)
        _copy_locked(source, destination, {
            'name': name, 'bytes': source.stat().st_size, 'sha256': expected_sha,
        })

    for name in sorted(native_runtime.FILES):
        destination = (stage / PurePosixPath(name).name if name.startswith('bin/')
                       else notices.joinpath(*PurePosixPath(name).parts))
        copy(runtime.joinpath(*PurePosixPath(name).parts), destination, native_files[name], name)
    copy(runtime / native_runtime.MANIFEST, notices / native_runtime.MANIFEST,
         native_report['manifest_sha256'], native_runtime.MANIFEST)
    for name, checksum in native_runtime.HOST_DLLS.items():
        copy(root / 'runtime' / name, stage / name, checksum, name)
    python_notice = 'runtime/LICENSE.txt'
    checksum = outer['files'].get(python_notice)
    if not isinstance(checksum, str) or len(checksum) != 64:
        raise ValueError('The bundled Python license is missing from its retained inventory.')
    copy(root / python_notice, notices / 'PYTHON_LICENSE.txt', checksum, python_notice)
    if native_runtime._bundle_admission(root) != (runtime, outer_digest):
        raise ValueError('The native installation changed during the voice dependency copy.')
    native_runtime._check_host(root)
    return {
        'method': 'existing-verified-private-runtime',
        'source_lock_sha256': native_runtime.SOURCE_LOCK_SHA256,
        'native_manifest_sha256': native_report['manifest_sha256'],
        'dlls': {**{name: value[1] for name, value in native_runtime.DLLS.items()},
                 **native_runtime.HOST_DLLS},
        'original_notices': 'native-notices',
    }


def _json_file(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def prepare(cache, output, *, accept_local_terms=False, native_bundle=None):
    if accept_local_terms is not True:
        raise ValueError('Review the exact model card and local runtime terms before preparation.')
    plan = inputs()
    cache = checked_directory(cache)
    output = local_path(output, must_exist=False)
    parent = checked_directory(output.parent)
    if os.path.lexists(output):
        raise FileExistsError('The Ukrainian voice destination already exists.')
    records = {record['name']: record for record in plan['downloads']}
    archived = records[plan['archive']['name']]
    # Bind extraction to these verified bytes, not a second read of a mutable ZIP.
    raw = _read_locked(cache / archived['name'], archived)
    with tempfile.TemporaryDirectory(prefix='.piper-prepare-', dir=parent) as temporary:
        stage = Path(temporary) / 'voice'
        stage.mkdir()
        _extract(raw, stage, plan)
        for record in plan['downloads']:
            if record['name'] != archived['name']:
                _copy_locked(cache / record['name'], stage / record['name'], record)
        native = (_copy_native_dependencies(native_bundle, stage)
                  if native_bundle is not None else None)
        _json_file(stage / 'PROVENANCE.json', {
            'source_lock_sha256': LOCK_SHA256,
            'native_dependencies': native,
            **{name: plan[name] for name in ('name', 'platform', 'runtime_release',
                'runtime_source_commit', 'model_revision', 'downloads', 'rights')},
        })
        model = plan['model']
        config = json.loads((stage / model['config']).read_text(encoding='utf-8'),
                            object_pairs_hook=_unique)
        if (config.get('phoneme_type') != model['phoneme_type']
                or config.get('num_speakers') != len(model['speakers'])
                or config.get('speaker_id_map') != model['speakers']
                or config.get('audio', {}).get('sample_rate') != model['sample_rate']):
            raise ValueError('The pinned model configuration has unexpected voice capabilities.')
        manifest = {
            'schema_version': 1, 'engine': 'piper',
            'model_id': 'ukrainian_tts-medium-3speakers',
            'revision': plan['model_revision'],
            'license': 'CC0 dataset declaration; Piper MIT with native dependencies; local use only',
            'license_accepted': True, 'trusted_weights': True,
            'personal_noncommercial': True,
            'settings': {
                'cli': 'standalone', 'executable': 'piper.exe',
                'model': model['file'], 'config': model['config'],
                'language': model['language'], 'name': 'Ukrainian TTS',
                'speaker_ids': sorted(model['speakers'].values()),
            },
            'files': {path.relative_to(stage).as_posix(): digest_file(path)
                      for path in sorted(stage.rglob('*')) if path.is_file()},
        }
        _json_file(stage / MANIFEST_NAME, manifest)
        prepared = LocalModelManifest.load(stage / MANIFEST_NAME, engine='piper')
        prepared.verify(require_complete=True, require_unlinked=True)
        expected = prepared.manifest_sha256
        publish_directory_no_replace(stage, output)
    published = LocalModelManifest.load(output / MANIFEST_NAME, engine='piper',
                                        expected_sha256=expected)
    checked = published.verify(require_complete=True, require_unlinked=True)
    return {
        'status': 'PREPARED', 'manifest': str(published.path),
        'manifest_sha256': expected, 'files': checked['files'], 'bytes': checked['bytes'],
        'source_lock_sha256': LOCK_SHA256, 'native_execution': 'NOT_RUN',
        'public_redistribution_cleared': False,
        'private_native_dependencies': native is not None and native['method'] == 'existing-verified-private-runtime',
        'system_native_dependencies': native is not None and native['method'] == 'existing-system32-runtime',
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--accept-local-terms', action='store_true')
    parser.add_argument('--native-bundle', type=Path, help='Existing admitted bundle with its private native runtime.')
    args = parser.parse_args(argv)
    try:
        print(json.dumps(prepare(args.cache, args.output,
                         accept_local_terms=args.accept_local_terms, native_bundle=args.native_bundle),
                         ensure_ascii=False, indent=2))
        return 0
    except Exception as error:
        print('Ukrainian voice preparation failed: ' + type(error).__name__ + ': ' + str(error),
              file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
