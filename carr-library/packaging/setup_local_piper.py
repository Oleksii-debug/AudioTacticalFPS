"""Explicit Windows setup for the existing registered Ukrainian Piper adapter.

A plan does not download or register anything. The download path prepares a
new private runtime from exact public sources; it never changes the application
installation, existing engine profiles, or source text.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import ssl
import struct
import subprocess
import sys
import tarfile
import tempfile
from time import monotonic
import urllib.parse
import urllib.request
from uuid import uuid4

from carr_library.audio.jobs import checked_directory, verified_reader
from carr_library.audio.model_manifest import LocalModelManifest, digest_file, local_path
from carr_library.file_publication import publish_directory_no_replace
from carr_library.installation_lease import installed_entrypoint

HERE = Path(__file__).absolute().parent
MODEL_REPO = 'rhasspy/piper-voices'
MODEL_REVISION = '0f820d155f56c1eff931a0089e248431b2194181'
MODEL_PREFIX = 'uk/uk_UA/ukrainian_tts/medium/'
MODEL_NAMES = ('uk_UA-ukrainian_tts-medium.onnx',
               'uk_UA-ukrainian_tts-medium.onnx.json', 'MODEL_CARD')
# Exact immutable upstream tree and raw-file identities were independently
# checked before admitting this setup flow. No Hub client or model discovery
# dependency is required in either installed application profile.
MODEL_ASSETS = {
    MODEL_NAMES[0]: (76735663,
        '7920419ac5f6fd8b6450520f24b52ed5a319cb53dd018fbcd71c9e079cbac84f',
        '355c89e8df1efc9df0fe0ce63e240196d6fd711e'),
    MODEL_NAMES[1]: (2002,
        '4e96e72917ca9b94edc77d6ccfee03a73f450ba2fc1ca93c2e562bc014e5aa55',
        'c13f1ec4dff625299bc5607f8d4b1a35f8bcb9d0'),
    MODEL_NAMES[2]: (266,
        'cb77fd7742b78f3bdfd2457c7ef712cfb153193af3b21325821df4ca8d8030de',
        '1543557c937670df86ce66e29ecce1ecb462e471'),
}
PIPER_URL = ('https://github.com/OHF-Voice/piper1-gpl/releases/download/v1.8.0/'
             'piper_tts-1.8.0-cp39-abi3-win_amd64.whl')
PIPER_SHA256 = '5da9bfdb05dfe15da3536859d422e605483ffa6d2b3ec2c5b9593bae6b5aa6a4'
# These five inference dependencies are the existing reviewed Windows semantic
# closure. pathvalidate is Piper's additional MIT dependency; its publisher
# wheel SHA-256 is recorded at https://pypi.org/project/pathvalidate/3.3.1/.
DEPENDENCIES = {
    'flatbuffers': ('25.12.19', '7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4'),
    'numpy': ('2.3.5', 'a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c'),
    'onnxruntime': ('1.32.0', 'd7e0c45cc5f456ad7805e6dd256a7662736cda9c2fd17becae194eb3c2f6df72'),
    'packaging': ('26.4', '81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2'),
    'protobuf': ('7.36.2', 'a300819d441e078a5608c0d3c709796bb548136058fda017ae51d425b44fd353'),
    'pathvalidate': ('3.3.1', '5263baab691f8e1af96092fa5137ee17df5bdfbd6cff1fcac4d6ef4bc2e1735f'),
}
DOWNLOAD_HOSTS = frozenset(('github.com', 'release-assets.githubusercontent.com',
                            'objects.githubusercontent.com', 'conda.anaconda.org',
                            'huggingface.co', 'us.aws.cdn.hf.co'))


def plan():
    return dict(schema=1, engine='piper', runtime='Piper 1.8.0 / Windows x64 / CPython 3.11',
                model=MODEL_REPO, revision=MODEL_REVISION, language='uk',
                speakers=['lada', 'mykyta', 'tetiana'], sample_rate=22050,
                engine_license='GPL-3.0-or-later', dataset_license='CC0-1.0',
                model_training='from scratch, as declared by the exact upstream model card',
                source_card=f'https://huggingface.co/{MODEL_REPO}/blob/{MODEL_REVISION}/{MODEL_PREFIX}MODEL_CARD',
                scope='private local installation; no registration or inference by setup',
                downloads='explicit --download --accept-licenses only')


def _json(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        stream.write('\n')


def _url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError('The fixed runtime download left its reviewed HTTPS hosts.')
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 4
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _download(url, path, checksum, maximum, *, exact_bytes=None):
    _url(url)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                         urllib.request.HTTPSHandler(context=context))
    deadline, count, actual = monotonic() + 900, 0, hashlib.sha256()
    request = urllib.request.Request(url, headers={'Accept-Encoding': 'identity',
        'User-Agent': 'Resonance-explicit-Piper-setup/1'})
    with opener.open(request, timeout=30) as response, path.open('xb') as output:
        _url(response.geturl())
        if response.status != 200:
            raise ValueError('The runtime download is not a complete response.')
        while True:
            if monotonic() >= deadline:
                raise TimeoutError('The runtime download exceeded its time budget.')
            block = response.read1(min(1024 * 1024, maximum - count + 1))
            if not block:
                break
            count += len(block)
            if count > maximum or shutil.disk_usage(path.parent).free < 64 * 1024**2:
                raise OSError('The runtime download exceeds its size or free-space budget.')
            actual.update(block)
            output.write(block)
        output.flush()
        os.fsync(output.fileno())
    if (monotonic() >= deadline or actual.hexdigest() != checksum
            or exact_bytes is not None and count != exact_bytes):
        raise ValueError('The runtime download failed its exact identity check.')


def _outside_installation(value):
    candidate = Path(value)
    if not candidate.is_absolute() or '..' in candidate.parts:
        raise ValueError('Choose an absolute new local runtime folder.')
    output = local_path(candidate, must_exist=False)
    installation = HERE.parent.parent if HERE.name == 'piper-setup' and HERE.parent.name == 'tools' else HERE.parent
    installation = local_path(installation)
    if output.is_relative_to(installation) or installation.is_relative_to(output):
        raise ValueError('Keep the optional runtime outside the application installation.')
    if os.path.lexists(output):
        raise FileExistsError('The selected runtime folder already exists.')
    return output


def _model(stage):
    destination = stage / 'voices'
    destination.mkdir()
    records = {}
    for name in MODEL_NAMES:
        size, expected, upstream_blob = MODEL_ASSETS[name]
        target = destination / name
        url = f'https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REVISION}/{MODEL_PREFIX}{name}'
        _download(url, target, expected, size, exact_bytes=size)
        checksum = digest_file(target)
        if checksum != expected:
            raise ValueError('The downloaded model asset changed after verification.')
        if not name.endswith('.onnx'):
            raw = target.read_bytes()
            git_blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
            if git_blob != upstream_blob:
                raise ValueError('The model metadata differs from its exact upstream Git blob.')
        records[name] = dict(bytes=size, sha256=checksum, upstream_blob=upstream_blob,
                             upstream_lfs_sha256=expected if name.endswith('.onnx') else None)
    config = json.loads((destination / MODEL_NAMES[1]).read_text(encoding='utf-8'))
    if (config['phoneme_type'] != 'text' or config['num_speakers'] != 3
            or config['audio']['sample_rate'] != 22050
            or config['speaker_id_map'] != {'lada': 0, 'mykyta': 1, 'tetiana': 2}
            or config['phoneme_id_map'].get('\u0301') != [45]):
        raise ValueError('The exact Ukrainian speaker or stress contract differs.')
    card = (destination / 'MODEL_CARD').read_text(encoding='utf-8')
    if '* License: CC0' not in card or 'Trained from scratch.' not in card:
        raise ValueError('The exact model card needs another license/training review.')
    return records


def prepare_python_runtime(scratch, environment, *, native_snapshot=None):
    """Reuse the existing private CPython/native closure for a local engine."""
    from carr_library.native_runtime import SOURCE_LOCK_SHA256
    with verified_reader(HERE / 'native-runtime/source-lock.json') as stream:
        lock_raw = stream.read(64 * 1024 + 1)
    if len(lock_raw) > 64 * 1024 or hashlib.sha256(lock_raw).hexdigest() != SOURCE_LOCK_SHA256:
        raise ValueError('The reviewed native runtime source lock changed.')
    lock = json.loads(lock_raw)
    host, native = lock['host_python'], lock['package']
    python_archive = scratch / 'python.tar.gz'
    _download(host['url'], python_archive, host['archive_sha256'], 128 * 1024**2)
    with tarfile.open(python_archive, 'r:gz') as archive:
        members = archive.getmembers()
        if len(members) > 50000 or sum(item.size for item in members) > 512 * 1024**2:
            raise ValueError('The pinned Python archive exceeds its extraction budget.')
        for item in members:
            parts = Path(item.name).parts
            if (not parts or parts[0] != 'python' or '..' in parts
                    or not (item.isfile() or item.isdir())):
                raise ValueError('The pinned Python archive contains an unexpected entry.')
        archive.extractall(scratch / 'unpacked', filter='data')
    stage = scratch / 'unpacked/python'
    # The existing worker intentionally starts Python with -I -S. An explicit
    # local path file retains only this complete runtime's standard library
    # and reviewed dependencies, without ambient user/site-package imports.
    (stage / 'python311._pth').write_text('.\nLib\nDLLs\n', encoding='ascii')
    native_archive = scratch / 'native.conda'
    _download(native['url'], native_archive, native['sha256'], native['size'], exact_bytes=native['size'])
    # zstandard is a build helper, not a dependency of the sealed application
    # or the completed speech runtime. Keep it in an owned temporary target
    # and a separate process, so native DLL handles close before cleanup.
    controller = scratch / 'setup-tools'
    controller_lock = scratch / 'setup-tools.lock'
    controller_sha = 'daab68faadb847063d0c56f361a289c4f268706b598afbf9ad113cbe5c38b6b2'
    controller_lock.write_text('zstandard==0.25.0 --hash=sha256:' + controller_sha + '\n', encoding='ascii')
    subprocess.run([sys.executable, '-I', '-B', '-m', 'pip', '--isolated', 'install',
        '--index-url', 'https://pypi.org/simple', '--only-binary=:all:', '--no-deps',
        '--require-hashes', '--no-compile', '--target', str(controller), '-r', str(controller_lock)],
        check=True, timeout=300, env=environment)
    supplement = scratch / 'native'
    if native_snapshot is None:
        bootstrap = ('import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); '
                     'sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name="__main__")')
        helper_args = [str(HERE / 'prepare_native_runtime.py')]
    else:
        raw, original, checksum = (native_snapshot[key] for key in ('raw', 'path', 'sha256'))
        if (type(raw) is not bytes or len(raw) > 512 * 1024
                or original != str(HERE / 'prepare_native_runtime.py')
                or hashlib.sha256(raw).hexdigest() != checksum):
            raise ValueError('The captured native preparer is invalid.')
        captured = scratch / 'admitted-native-preparer.py'
        with captured.open('xb') as stream:
            stream.write(raw)
        bootstrap = (
            'import hashlib,sys; controller,captured,original,expected=sys.argv[1:5]; '
            'sys.path.insert(0,controller); '
            'raw=open(captured,"rb").read(524289); '
            'assert len(raw)<=524288 and hashlib.sha256(raw).hexdigest()==expected; '
            'sys.argv=[original]+sys.argv[5:]; '
            'exec(compile(raw,original,"exec"),'
            '{"__name__":"__main__","__file__":original,"__package__":None})')
        helper_args = [str(captured), original, checksum]
    subprocess.run([sys.executable, '-I', '-B', '-c', bootstrap, str(controller),
        *helper_args, '--package', str(native_archive),
        '--output', str(supplement)], check=True, timeout=120, env=environment)
    controller_notice = stage / 'setup-controller-notices'
    controller_notice.mkdir()
    metadata = controller / 'zstandard-0.25.0.dist-info'
    shutil.copyfile(metadata / 'METADATA', controller_notice / 'zstandard-METADATA.txt')
    notices = [p for p in metadata.rglob('*') if p.is_file()
               and any(label in p.name.upper() for label in ('LICENSE', 'COPYING', 'NOTICE'))]
    if not notices:
        raise ValueError('The temporary setup dependency omitted its original license notice.')
    for item in notices:
        target = controller_notice / item.relative_to(metadata)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(item, target)
    for path in (supplement / 'bin').iterdir():
        shutil.copyfile(path, stage / path.name)
    shutil.copytree(supplement, stage / 'native-runtime-notices')
    shutil.copytree(HERE / 'runtime-notices', stage / 'python-runtime-notices')
    return stage, host, controller_sha


def prepare(output):
    if sys.platform != 'win32' or struct.calcsize('P') != 8 or sys.version_info[:2] != (3, 11):
        raise ValueError('This pinned local runtime requires Windows x64.')
    output = _outside_installation(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    checked_directory(output.parent)
    if shutil.disk_usage(output.parent).free < 2 * 1024**3:
        raise OSError('The runtime preparation needs 2 GiB free working space.')
    if any(len(checksum) != 64 for _, checksum in DEPENDENCIES.values()):
        raise ValueError('The pinned inference dependency inventory is invalid.')
    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE='1',
        HF_HUB_OFFLINE='0', HF_HUB_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_IMPLICIT_TOKEN='1')
    with tempfile.TemporaryDirectory(prefix='.piper-prepare-', dir=output.parent) as scratch:
        scratch = Path(scratch)
        stage, host, controller_sha = prepare_python_runtime(scratch, environment)
        piper_wheel = scratch / PIPER_URL.rsplit('/', 1)[1]
        _download(PIPER_URL, piper_wheel, PIPER_SHA256, 34119688, exact_bytes=34119688)
        requirements = scratch / 'inference.lock'
        requirements.write_text('\n'.join(
            f'{name}=={version} --hash=sha256:{checksum}' for name, (version, checksum) in DEPENDENCIES.items()
        ) + '\n' + f'{piper_wheel.as_uri()} --hash=sha256:{PIPER_SHA256}\n', encoding='utf-8')
        subprocess.run([sys.executable, '-I', '-B', '-m', 'pip', '--isolated', 'install',
            '--index-url', 'https://pypi.org/simple', '--only-binary=:all:', '--no-deps',
            '--require-hashes', '--no-compile', '--target', str(stage / 'Lib'),
            '-r', str(requirements), '--report', str(scratch / 'pip-install.json')],
            check=True, timeout=900, env=environment)
        assets = _model(stage)
        checks = (
            'import importlib.metadata as m,json,pathlib,sys; '
            'names=("piper-tts","onnxruntime","numpy","flatbuffers","packaging","protobuf","pathvalidate"); '
            'print(json.dumps({n:m.version(n) for n in names})); '
            'import piper,onnxruntime; '
            'assert pathlib.Path(piper.__file__).resolve().is_relative_to(pathlib.Path(sys.executable).parent); '
            'assert pathlib.Path(onnxruntime.__file__).resolve().is_relative_to(pathlib.Path(sys.executable).parent)'
        )
        versions = json.loads(subprocess.check_output([str(stage / 'python.exe'), '-I', '-S', '-B', '-c', checks],
            cwd=stage, env=environment, timeout=60, text=True))
        if versions != {**{name: value[0] for name, value in DEPENDENCIES.items()}, 'piper-tts': '1.8.0'}:
            raise ValueError('The local inference runtime resolved unexpected distributions.')
        _json(stage / 'setup-provenance.json', dict(
            **plan(), model_files=assets, dependencies=versions, python_archive_sha256=host['archive_sha256'],
            piper_wheel_sha256=PIPER_SHA256,
            setup_controller=dict(name='zstandard', version='0.25.0', wheel_sha256=controller_sha,
                                  scope='temporary preparation child; original notices retained'),
            native_source_lock_sha256=digest_file(HERE / 'native-runtime/source-lock.json')))
        inventory = {path.relative_to(stage).as_posix(): digest_file(path)
                     for path in sorted(stage.rglob('*')) if path.is_file()}
        manifest = stage / 'piper-manifest.json'
        _json(manifest, dict(schema_version=1, engine='piper',
            model_id='ukrainian_tts-medium-three-speakers', revision=MODEL_REVISION,
            license='Piper GPL-3.0-or-later; Ukrainian TTS dataset CC0-1.0; included runtime notices',
            license_accepted=True, trusted_weights=True, personal_noncommercial=False, files=inventory,
            settings=dict(executable='python.exe', cli='python-module', language='uk',
                name='Українські голоси Piper', model='voices/' + MODEL_NAMES[0],
                config='voices/' + MODEL_NAMES[1], speaker_ids=[0, 1, 2])))
        LocalModelManifest.load(manifest, engine='piper').verify(require_complete=True, require_unlinked=True)
        publish_directory_no_replace(stage, output)
    chosen = output / 'piper-manifest.json'
    result = LocalModelManifest.load(chosen, engine='piper')
    result.verify(require_complete=True, require_unlinked=True)
    return dict(status='PREPARED', manifest=str(chosen), manifest_sha256=result.manifest_sha256,
                next_step='Open Local engine profiles, choose this manifest, review and save registration.')


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='New folder outside the application installation.')
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument('--interactive', action='store_true', help='Review the plan and require YES before download.')
    consent.add_argument('--download', action='store_true', help='Explicitly prepare the private speech runtime.')
    parser.add_argument('--accept-licenses', action='store_true')
    args = parser.parse_args(argv)
    if not args.download and not args.interactive:
        print(json.dumps(plan(), ensure_ascii=False, indent=2))
        return 0
    if args.download and not args.accept_licenses:
        parser.error('Review the listed licenses and use --accept-licenses for this private installation.')
    try:
        if args.output is None:
            base = os.environ.get('LOCALAPPDATA')
            if not base:
                parser.error('LOCALAPPDATA is unavailable; choose --output.')
            stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
            args.output = Path(base) / 'Resonance/runtimes' / ('piper-uk-' + stamp + '-' + uuid4().hex[:8])
        args.output = _outside_installation(args.output)
        if args.interactive:
            print('Resonance: установлення українських голосів Piper')
            print('Голоси: Лада, Микита, Тетяна. Мова: українська.')
            print('Рушій Piper 1.8.0: GPL-3.0-or-later. Навчальний набір даних: CC0-1.0 за карткою моделі.')
            print('Картка моделі: ' + plan()['source_card'])
            print('Потрібні інтернет для завантаження та 2 ГіБ вільного місця.')
            print('Нова папка: ' + str(args.output))
            print('Оригінальні ліцензії зберігаються разом із голосами.')
            print('Після підготовки ви окремо виберете й перевірите цей профіль у програмі.')
            if input('Введіть YES, щоб прийняти зазначені ліцензії та завантажити голоси: ').strip() != 'YES':
                print('Скасовано до завантаження.')
                return 0
        # This is the explicitly requested setup child, never application startup.
        os.environ.update(HF_HUB_OFFLINE='0', HF_HUB_DISABLE_TELEMETRY='1',
                          HF_HUB_DISABLE_IMPLICIT_TOKEN='1')
        result = prepare(args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.interactive:
            print('Голоси підготовлено. Збережіть усю папку разом із ліцензіями.')
            print('У Resonance відкрийте Інструменти → Профілі локальних рушіїв.')
            print('Натисніть Вибрати й перевірити маніфест та виберіть цей файл:')
            print(result['manifest'])
            print('Після перевірки натисніть Зберегти перевірену реєстрацію.')
        return 0
    except EOFError:
        print('Скасовано: підтвердження не отримано.')
        return 0
    except KeyboardInterrupt:
        print('\nУстановлення перервано. Реєстрації голосів не змінено.', file=sys.stderr)
        return 130
    except Exception as error:
        print('Не вдалося підготувати голоси: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
