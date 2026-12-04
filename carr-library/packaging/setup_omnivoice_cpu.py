"""Prepare the fixed local OmniVoice CPU package for the ordinary voice dialog.

No model download, native build, server or automatic voice registration occurs.
The separately delivered archive and every installed file have fixed identities.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
import sys
from tempfile import TemporaryDirectory
import zipfile

from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.engines import _run
from carr_library.audio.jobs import (checked_directory, file_identity, publish_noreplace,
                                     regular_file, verified_reader)
from carr_library.audio.model_manifest import ModelManifestError, local_path, offline_environment
from carr_library.installation_lease import installed_entrypoint
from carr_library.preferences import selected_interface_language

HERE = Path(__file__).resolve().parent
ARCHIVE_BYTES = 796551199
ARCHIVE_SHA256 = '0745ab29d579b518b8327e8d76373bc20c3d325b8dcaf861ced22af872df421a'
ARCHIVE_PREFIX = 'OmniVoice-CPU-AVX2/'
MANIFEST = (HERE / 'omnivoice-cpu-setup' if HERE.name == 'packaging' else HERE) / cpu.MANIFEST_NAME
DISK_RESERVE = 512 * 1024**2


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('CPU voice setup cancelled.')


def _hash(stream, *, maximum, cancelled):
    digest, total = sha256(), 0
    stream.seek(0)
    while True:
        _cancel(cancelled)
        block = stream.read(1024**2)
        if not block:
            break
        total += len(block)
        if total > maximum:
            raise ModelManifestError('The selected CPU voice archive exceeds its exact byte limit.')
        digest.update(block)
    _cancel(cancelled)
    stream.seek(0)
    return total, digest.hexdigest()


def _guard_output(destination):
    destination = local_path(destination, must_exist=False)
    roots = {Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve(), HERE}
    if Path(sys.prefix).name.casefold() == '.venv':
        roots.add(Path(sys.prefix).resolve().parent)
    if HERE.name == 'packaging':
        roots.add(HERE.parent)
    elif HERE.name == 'omnivoice-cpu-setup':
        roots.add(HERE.parent.parent)
    if any(destination == root or destination.is_relative_to(root) for root in roots):
        raise ValueError('Choose a new CPU voice folder outside the application and Python runtime.')
    if os.path.lexists(destination):
        raise FileExistsError('The CPU voice destination already exists. Choose a new folder.')
    return destination


def default_destination():
    base = os.environ.get('LOCALAPPDATA')
    if type(base) is not str or not base:
        raise ValueError('Choose a new CPU voice folder; LOCALAPPDATA is unavailable.')
    return local_path(Path(base) / 'Resonance' / 'runtimes' / 'omnivoice-cpu-avx2', must_exist=False)


def _existing_parent(path):
    current = path
    while not os.path.lexists(current):
        if current == current.parent:
            raise ValueError('Choose a local destination with an existing drive.')
        current = current.parent
    return checked_directory(current)


def _prepare_parent(path):
    missing, current = [], path
    while not os.path.lexists(current):
        missing.append(current)
        current = current.parent
    current = checked_directory(current)
    for directory in reversed(missing):
        # No exist_ok fallback: an unexpected competing creator is a refusal.
        checked_directory(directory.parent)
        directory.mkdir()
        checked_directory(directory)
    return checked_directory(path)


def _disk_room(path, required):
    if shutil.disk_usage(path).free < required:
        raise OSError('There is not enough free space for the CPU voice package and its 512 MiB reserve.')


def _members(archive, expected):
    members = archive.infolist()
    if len(members) != len(expected) or len(members) > cpu.MAX_FILES:
        raise ModelManifestError('The complete CPU voice archive inventory differs.')
    selected, seen, total = {}, set(), 0
    for info in members:
        name = info.orig_filename
        if not name.startswith(ARCHIVE_PREFIX):
            raise ModelManifestError('The CPU voice archive root differs.')
        relative = name[len(ARCHIVE_PREFIX):]
        cpu.relative_name(relative)
        mode = info.external_attr >> 16
        if (name != info.filename or relative.casefold() in seen or relative not in expected
                or info.is_dir() or info.flag_bits & 1
                or stat.S_IFMT(mode) != stat.S_IFREG or info.compress_type != zipfile.ZIP_STORED
                or info.file_size != expected[relative]['bytes']):
            raise ModelManifestError('The CPU voice archive contains an unexpected or aliased file.')
        seen.add(relative.casefold())
        total += info.file_size
        selected[relative] = info
    if set(selected) != set(expected) or total >= cpu.MAX_BYTES:
        raise ModelManifestError('The complete CPU voice archive exceeds its fixed inventory.')
    return selected


def _manifest_bytes(manifest_path, cancelled):
    manifest_path = local_path(manifest_path)
    info = regular_file(manifest_path)
    if not 0 < info.st_size <= cpu.MAX_MANIFEST_BYTES:
        raise ModelManifestError('The shipped CPU voice manifest exceeds its byte limit.')
    with verified_reader(manifest_path, expected_identity=file_identity(info)) as stream:
        raw = stream.read(cpu.MAX_MANIFEST_BYTES + 1)
        _cancel(cancelled)
        value = cpu.read_manifest(raw)
    return raw, value


def verify_runtime(folder, *, cancelled=lambda: False):
    """Read-only admission of the complete selected runtime; no voice inference."""
    _cancel(cancelled)
    with cpu.verified_runtime(folder, cancelled) as (root, python, python_sha, catalog):
        cpu.check_cpu(python, run=_run, env=offline_environment(), cancelled=cancelled)
        result = {'status': 'READY', 'runtime_id': cpu.RUNTIME_ID,
                  'manifest_sha256': cpu.MANIFEST_SHA256, 'folder': str(root),
                  'python_sha256': python_sha, 'minimum_cpu': list(cpu.MINIMUM_CPU),
                  'voice_profile': 'NOT_CREATED', 'voice_inference': 'NOT_RUN'}
    return result


def prepare_package(package, destination, *, accept_model_license, manifest_path=None,
                    cancelled=lambda: False, progress=lambda message: None):
    """Copy only the fixed full package into a fresh, external, verified folder."""
    _cancel(cancelled)
    if accept_model_license is not True:
        raise PermissionError('Confirm the model conditions and personal noncommercial use before preparation.')
    if not callable(progress):
        raise TypeError('Use a progress callback.')
    destination = _guard_output(destination)
    package = local_path(package)
    package_info = regular_file(package)
    if package_info.st_size != ARCHIVE_BYTES:
        raise ModelManifestError('Choose the exact delivered OmniVoice CPU archive.')
    raw_manifest, manifest = _manifest_bytes(MANIFEST if manifest_path is None else manifest_path, cancelled)
    expanded = sum(row['bytes'] for row in manifest['files'].values()) + len(raw_manifest)
    _disk_room(_existing_parent(destination.parent), expanded + DISK_RESERVE)
    with verified_reader(package, expected_identity=file_identity(package_info)) as incoming:
        if _hash(incoming, maximum=ARCHIVE_BYTES, cancelled=cancelled) != (ARCHIVE_BYTES, ARCHIVE_SHA256):
            raise ModelManifestError('The complete delivered CPU voice archive changed.')
        progress('archive_verified')
        with zipfile.ZipFile(incoming, 'r') as archive:
            selected = _members(archive, manifest['files'])
            parent = _prepare_parent(destination.parent).stat()
            _disk_room(destination.parent, expanded + DISK_RESERVE)
            with TemporaryDirectory(prefix='.omnivoice-cpu-setup-', dir=destination.parent) as temporary:
                stage = Path(temporary) / 'runtime'
                stage.mkdir()
                for index, name in enumerate(sorted(selected), 1):
                    _cancel(cancelled)
                    output = stage / name
                    output.parent.mkdir(parents=True, exist_ok=True)
                    expected = manifest['files'][name]
                    total, digest = 0, sha256()
                    with archive.open(selected[name], 'r') as source, output.open('xb') as target:
                        while True:
                            _cancel(cancelled)
                            block = source.read(1024**2)
                            if not block:
                                break
                            total += len(block)
                            if total > expected['bytes']:
                                raise ModelManifestError('A CPU voice archive member exceeds its fixed size.')
                            _disk_room(stage, DISK_RESERVE + len(block))
                            target.write(block)
                            digest.update(block)
                    if total != expected['bytes'] or digest.hexdigest() != expected['sha256']:
                        raise ModelManifestError('A complete CPU voice archive member changed.')
                    if index % 100 == 0 or index == len(selected):
                        progress('files:' + str(index) + '/' + str(len(selected)))
                _disk_room(stage, DISK_RESERVE + len(raw_manifest))
                (stage / cpu.MANIFEST_NAME).write_bytes(raw_manifest)
                _cancel(cancelled)
                # Fixed Python and all importable code remain held during the
                # CPU capability probe; no DLL/model inference occurs here.
                verify_runtime(stage, cancelled=cancelled)
                _cancel(cancelled)
                if not os.path.samestat(parent, checked_directory(destination.parent).stat()):
                    raise ModelManifestError('The selected CPU voice destination parent changed.')
                _disk_room(destination.parent, DISK_RESERVE)
                publish_noreplace(stage, destination, cancelled=cancelled,
                                  expected_parent_identity=(parent.st_dev, parent.st_ino))
    return {'status': 'READY', 'folder': str(destination), 'runtime_id': cpu.RUNTIME_ID,
            'manifest_sha256': cpu.MANIFEST_SHA256, 'minimum_cpu': list(cpu.MINIMUM_CPU),
            'files': len(manifest['files']), 'archive_sha256': ARCHIVE_SHA256,
            'voice_profile': 'NOT_CREATED', 'voice_inference': 'NOT_RUN'}


_TEXT = {
    'en': {
        'title': 'Prepare local CPU voice cloning',
        'requirements': 'This package needs Windows x64, AVX2 and FMA. It works locally after preparation.',
        'package': 'Path to the delivered OmniVoice CPU ZIP: ',
        'folder': 'New CPU voice folder [{default}]: ',
        'consent': 'I accept the supplied model conditions for personal noncommercial use [yes/no]: ',
        'declined': 'Preparation was cancelled. No runtime was installed.',
        'archive_verified': 'The complete delivered archive is verified.',
        'files': 'Verified files',
        'ready': 'CPU voice runtime is ready: ',
        'next': 'In Audio Studio, register an OmniVoice voice using this folder and an authorized reference recording with its exact transcript.',
    },
    'uk': {
        'title': 'Підготовка локального клонування голосу на CPU',
        'requirements': 'Потрібні Windows x64, AVX2 та FMA. Після підготовки голос працює локально.',
        'package': 'Шлях до наданого ZIP-пакета голосу OmniVoice CPU: ',
        'folder': 'Нова папка голосового середовища [{default}]: ',
        'consent': 'Приймаю надані умови моделі для особистого некомерційного використання [так/ні]: ',
        'declined': 'Підготовку скасовано. Голосове середовище не встановлено.',
        'archive_verified': 'Цілісність наданого архіву перевірено.',
        'files': 'Перевірено файлів',
        'ready': 'Голосове середовище CPU готове: ',
        'next': 'В Аудіостудії зареєструйте голос OmniVoice: виберіть цю папку, дозволений запис голосу та його точний текст.',
    },
}


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--accept-model-license', action='store_true')
    parser.add_argument('--verify', type=Path)
    parser.add_argument('--interactive', action='store_true')
    parser.add_argument('--language', choices=('en', 'uk'))
    args = parser.parse_args(argv)
    try:
        language = args.language or selected_interface_language() or 'en'
        messages = _TEXT[language]
        if args.verify is not None:
            if args.interactive or args.package is not None or args.output is not None or args.accept_model_license:
                parser.error('--verify cannot be combined with preparation options.')
            result = verify_runtime(args.verify)
        else:
            if args.interactive:
                if args.package is not None or args.output is not None or args.accept_model_license:
                    parser.error('Interactive preparation cannot receive hidden paths or consent.')
                print(messages['title'])
                print(messages['requirements'])
                accepted = input(messages['consent']).strip().casefold() in ('yes', 'так')
                if not accepted:
                    print(messages['declined'])
                    return 0
                package = input(messages['package']).strip().strip('"')
                default = default_destination()
                output = input(messages['folder'].format(default=default)).strip().strip('"') or str(default)
                if not package or not output:
                    raise ValueError('Choose the delivered ZIP and a new CPU voice folder.')
                args.package, args.output, args.accept_model_license = Path(package), Path(output), True
            if args.package is None or args.output is None:
                parser.error('Choose the delivered package and a new output folder, or use --interactive.')

            def progress(value):
                if value == 'archive_verified':
                    print(messages[value], flush=True)
                elif value.startswith('files:'):
                    print(messages['files'] + ': ' + value[6:], flush=True)

            result = prepare_package(args.package, args.output, accept_model_license=args.accept_model_license,
                                     progress=progress)
        print(messages['ready'] + result['folder'])
        print(messages['next'])
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
        return 0
    except EOFError:
        print(messages['declined'])
        return 0
    except (OSError, ValueError, RuntimeError, InterruptedError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
