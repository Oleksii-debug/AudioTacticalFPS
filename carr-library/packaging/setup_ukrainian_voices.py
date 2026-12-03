"""Install the pinned Ukrainian voices into the explicitly selected library.

Run without consent flags to inspect the plan. --interactive requires YES;
--download explicitly accepts unattended download, local preparation and
registration. Speech still uses the user's explicit voice and language choice.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import ssl
import struct
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from uuid import uuid4

from carr_library.audio.jobs import checked_directory, publish_noreplace, regular_file
from carr_library.audio.model_manifest import digest_file, local_path
from carr_library.data_paths import guard_data_directory
from carr_library.installation_lease import installed_entrypoint
from carr_library.runtime_settings import EngineProfileStore

HERE = Path(__file__).absolute().parent
RESERVE_BYTES = 64 * 1024 * 1024
DOWNLOAD_SECONDS = 600
DOWNLOAD_HOSTS = frozenset((
    'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com',
    'raw.githubusercontent.com', 'huggingface.co', 'cdn-lfs.huggingface.co',
    'cdn-lfs.hf.co', 'cdn-lfs-us-1.hf.co', 'cdn-lfs-eu-1.hf.co',
    'cas-bridge.xethub.hf.co', 'us.aws.cdn.hf.co',
))
PROFILE_NAME = 'Ukrainian TTS — Lada, Mykyta, Tetiana'


def _preparer():
    path = local_path(HERE / 'prepare_piper_voice.py')
    if regular_file(path).st_size > 128 * 1024:
        raise ValueError('The fixed Ukrainian voice preparer exceeds its source byte budget.')
    spec = importlib.util.spec_from_file_location('carr_ukrainian_voice_prepare', path)
    if spec is None or spec.loader is None:
        raise RuntimeError('The Ukrainian voice preparer cannot be loaded.')
    module = importlib.util.module_from_spec(spec)
    previous_path, previous_bytecode = list(sys.path), sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = previous_path
        sys.dont_write_bytecode = previous_bytecode
    return module


def _installation_root():
    if HERE.name == 'ukrainian-voices' and HERE.parent.name == 'tools':
        return local_path(HERE.parent.parent)
    return local_path(HERE.parent)


def _native_bundle():
    root = _installation_root()
    if not os.path.lexists(root / 'bundle-manifest.json'):
        return None  # Source/pip diagnostic; no bundled native authority is claimed.
    from carr_library import native_runtime
    runtime, _ = native_runtime._bundle_admission(root)
    if runtime is None:
        raise ValueError('This installation has no reviewed local native supplement. Run SetupLocalNative.cmd '
                         'from a fresh complete core package, then open its new Start-menu shortcut before adding voices.')
    native_runtime._check_host(root)
    return root


def _library(value=None):
    if value is None:
        from carr_library.preferences import selected_directory
        value = selected_directory()
        if value is None:
            from platformdirs import user_data_path
            value = user_data_path('Universal Research Library', appauthor=False, roaming=False)
    candidate = Path(value)
    if not candidate.is_absolute() or '..' in candidate.parts:
        raise ValueError('Choose an absolute existing library folder.')
    root = checked_directory(guard_data_directory(candidate))
    database = local_path(root / 'library.sqlite')
    if regular_file(database).st_nlink != 1 or os.path.lexists(root / '.restore-incomplete'):
        raise ValueError('Open a complete library in Resonance before adding its voices.')
    EngineProfileStore(root).snapshot()
    return root


def _default_output():
    base = os.environ.get('LOCALAPPDATA')
    if not base:
        raise ValueError('LOCALAPPDATA is unavailable. Choose a new folder with --output.')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    return Path(base) / 'Resonance' / 'runtimes' / ('piper-uk-' + stamp + '-' + uuid4().hex[:8])


def _output(value, library):
    candidate = Path(value)
    if not candidate.is_absolute() or '..' in candidate.parts:
        raise ValueError('Choose an absolute local output path without parent traversal.')
    output = local_path(candidate, must_exist=False)
    for existing in (_installation_root(), library):
        if output.is_relative_to(existing) or existing.is_relative_to(output):
            raise ValueError('Keep the voice runtime outside the application and library folders.')
    if os.path.lexists(output):
        raise FileExistsError('Choose a new output folder; existing files are never overwritten.')
    parent = output.parent
    while not parent.exists():
        parent = parent.parent
    checked_directory(parent)
    return output


def _remote_url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError('The voice download redirected outside its reviewed HTTPS hosts.')
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 4
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _remote_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _opener():
    # The fixed public downloads need neither ambient proxies nor credentials.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                      urllib.request.HTTPSHandler(context=context))


def _asset_identity(path, record):
    path = local_path(path)
    if regular_file(path).st_size != record['bytes'] or digest_file(path) != record['sha256']:
        raise ValueError('The voice input differs from its pinned size or SHA-256: ' + record['name'])
    return path


def _download(record, directory):
    directory = checked_directory(directory)
    if record not in _preparer().inputs()['downloads']:
        raise ValueError('The reviewed Ukrainian voice download plan changed.')
    destination = directory / record['name']
    if os.path.lexists(destination):
        raise FileExistsError('The voice download destination already exists.')
    request = urllib.request.Request(_remote_url(record['url']), headers={
        'User-Agent': 'Resonance-explicit-Ukrainian-voices/1', 'Accept-Encoding': 'identity'})
    descriptor, name = tempfile.mkstemp(prefix='.piper-', suffix='.partial', dir=directory)
    stage, owned = Path(name), os.fstat(descriptor)
    try:
        with os.fdopen(descriptor, 'wb') as output:
            checksum, count = hashlib.sha256(), 0
            deadline = time.monotonic() + DOWNLOAD_SECONDS
            with _opener().open(request, timeout=15) as response:
                _remote_url(response.geturl())
                if getattr(response, 'status', 200) != 200:
                    raise ValueError('The voice server did not return a complete response.')
                while True:
                    if time.monotonic() >= deadline:
                        raise TimeoutError('The explicit voice download exceeded its time budget.')
                    block = response.read1(min(1024 * 1024, record['bytes'] - count + 1))
                    if not block:
                        break
                    count += len(block)
                    if count > record['bytes']:
                        raise ValueError('The voice download exceeded its pinned byte count.')
                    if shutil.disk_usage(directory).free < len(block) + RESERVE_BYTES:
                        raise OSError('The voice download stopped to preserve the free disk reserve.')
                    checksum.update(block)
                    output.write(block)
                if time.monotonic() >= deadline:
                    raise TimeoutError('The explicit voice download exceeded its time budget.')
            if count != record['bytes'] or checksum.hexdigest() != record['sha256']:
                raise ValueError('The voice download failed its pinned size or SHA-256 check.')
            output.flush()
            os.fsync(output.fileno())
        current = stage.lstat()
        if (current.st_dev, current.st_ino) != (owned.st_dev, owned.st_ino):
            raise ValueError('The owned voice download stage was replaced.')
        _asset_identity(stage, record)
        publish_noreplace(stage, destination)
        _asset_identity(destination, record)
        return destination
    finally:
        if os.path.lexists(stage):
            current = stage.lstat()
            if (current.st_dev, current.st_ino) == (owned.st_dev, owned.st_ino):
                stage.unlink()


def install(output, library, *, cache=None):
    if sys.platform != 'win32' or struct.calcsize('P') != 8:
        raise ValueError('These reviewed voices use the Windows x64 Piper runtime.')
    library = _library(library)
    output = _output(output, library)
    # Retain this exact library directory identity throughout the download.
    store = EngineProfileStore(library)
    store.snapshot()
    database = regular_file(library / 'library.sqlite')
    database_identity = database.st_dev, database.st_ino
    preparer = _preparer()
    plan = preparer.inputs()
    native_bundle = _native_bundle()
    selected = checked_directory(cache) if cache is not None else None
    if selected is not None:
        for record in plan['downloads']:
            _asset_identity(selected / record['name'], record)
    output.parent.mkdir(parents=True, exist_ok=True)
    parent = checked_directory(output.parent)
    model_bytes = sum(item['bytes'] for item in plan['downloads']
                      if item['name'] != plan['archive']['name'])
    needed = 2 * (plan['archive']['unpacked_bytes'] + model_bytes) + RESERVE_BYTES
    if selected is None:
        needed += sum(item['bytes'] for item in plan['downloads'])
    if shutil.disk_usage(parent).free < needed:
        raise OSError('Not enough free space for the downloads, preparation and retained voices.')
    output.mkdir(mode=0o700, exist_ok=False)
    checked_directory(output)
    if selected is None:
        selected = output / 'downloads'
        selected.mkdir()
        for record in plan['downloads']:
            print('Завантаження / Downloading: ' + record['name'], flush=True)
            _download(record, selected)
    print('Перевірка файлів і підготовка трьох голосів...', flush=True)
    report = preparer.prepare(selected, output / 'runtime', accept_local_terms=True,
                              native_bundle=native_bundle)
    _library(library)
    current = regular_file(library / 'library.sqlite')
    if (current.st_dev, current.st_ino) != database_identity:
        raise ValueError('The selected library database was replaced during voice setup.')
    store.snapshot()
    profile = store.register(report['manifest'], name=PROFILE_NAME,
                             expected_sha256=report['manifest_sha256'])
    admitted = store.admit(profile.id, engine='piper')
    if admitted.manifest.manifest_sha256 != report['manifest_sha256']:
        raise ValueError('The registered voice identity changed after publication.')
    return {**report, 'status': 'REGISTERED', 'profile_id': profile.id,
            'library': str(library), 'registration_changed': True,
            'default_voice_changed': False}


def _show_plan(plan, output, library, cache):
    print('Resonance — українські голоси / Ukrainian voices')
    print('Голоси / Voices: Lada, Mykyta, Tetiana. Мова / Language: uk-UA.')
    print('Бібліотека / Library: ' + str(library))
    print('Нова папка голосів / New voice folder: ' + str(output))
    if cache is None:
        print('Завантаження / Download: ' + str(sum(r['bytes'] for r in plan['downloads'])) + ' bytes.')
        for record in plan['downloads']:
            print(record['name'] + ': ' + record['url'])
    else:
        print('Локальні перевірені файли / Existing local inputs: ' + str(cache))
    print('Ревізія моделі / Model revision: ' + plan['model_revision'])
    print('Piper: MIT. Картка моделі вказує CC0 для набору даних.')
    print('Оригінальні PIPER_LICENSE і MODEL_CARD залишаться поруч із голосами.')
    print('Нативні залежності мають власні умови; це локальне встановлення, не дозвіл на поширення.')
    print('Буде додано три локальні голоси до вказаної бібліотеки.')
    print('Текстів бібліотеки не надсилаємо. Голос читання ви обираєте самостійно.')
    print('Наголос можна вказати знаком U+0301: за́мок, замо́к.')
    print('Для цієї моделі пишіть числа словами; чужомовний текст потребує сумісного голосу.')


def _pause():
    try:
        input('Натисніть Enter, щоб закрити / Press Enter to close: ')
    except (EOFError, KeyboardInterrupt):
        pass


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', type=Path, help='Existing library; default is the saved active library.')
    parser.add_argument('--output', type=Path, help='New folder outside the program and library.')
    parser.add_argument('--cache', type=Path, help='Existing exact pinned inputs; no download.')
    parser.add_argument('--pause', action='store_true', help='Keep the setup console open until Enter.')
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument('--interactive', action='store_true', help='Require YES before local setup.')
    consent.add_argument('--download', action='store_true', help='Explicit unattended download and registration.')
    args = parser.parse_args(argv)
    try:
        if args.cache is not None and args.download:
            raise ValueError('Use --interactive with local inputs; --download selects the pinned public sources.')
        preparer = _preparer()
        plan = preparer.inputs()
        library = _library(args.library)
        native_bundle = _native_bundle()
        output = _output(args.output if args.output is not None else _default_output(), library)
        cache = checked_directory(args.cache) if args.cache is not None else None
        _show_plan(plan, output, library, cache)
        if native_bundle is not None:
            print('Буде збережено перевірені нативні бібліотеки та їхні оригінальні умови.')
        if not args.download:
            if not args.interactive:
                print('Лише план: файли та налаштування не змінено. Use --interactive to proceed.')
                return 0
            if input('Введіть YES для встановлення / Type YES to install: ').strip() != 'YES':
                print('Скасовано до завантаження / Cancelled before download.')
                return 0
        report = install(output, library, cache=cache)
        print('Додано три українські голоси / Three Ukrainian voices registered.')
        print('У вікні читання натисніть «Оновити», оберіть Lada, Mykyta або Tetiana.')
        print('Вибір цього голосу встановить мову uk-UA. Натисніть «Читати».')
        print('Keep the entire voice runtime folder: ' + str(Path(report['manifest']).parent))
        return 0
    except EOFError:
        print('Скасовано: підтвердження не отримано / Cancelled: no confirmation received.')
        return 0
    except KeyboardInterrupt:
        print('\nПерервано. Збережіть створені файли; перевірте список локальних голосів перед повтором.')
        return 130
    except Exception as error:
        print('Не вдалося встановити голоси / Voice setup failed: '
              + type(error).__name__ + ': ' + str(error), file=sys.stderr)
        print('Retain created files. Check Local engines before retrying registration.', file=sys.stderr)
        return 1
    finally:
        if args.pause:
            _pause()


if __name__ == '__main__':
    raise SystemExit(main())
