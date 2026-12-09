"""Prepare only pinned public Piper assets for the Studio runtime qualification.

This creates a new, separate test runtime, not an installed application or a
redistributable package. The model's pinned card declares CC0; Piper's pinned
source license is MIT. The runtime archive remains a third-party distribution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import os
import shutil
import stat
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

sys.dont_write_bytecode = True
REVISION = '0f820d155f56c1eff931a0089e248431b2194181'
MODEL_BASE = 'https://huggingface.co/rhasspy/piper-voices/resolve/' + REVISION + '/uk/uk_UA/ukrainian_tts/medium/'
ASSETS = {
    'piper_linux_x86_64.tar.gz': (26460462,
        'a50cb45f355b7af1f6d758c1b360717877ba0a398cc8cbe6d2a7a3a26e225992',
        'https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_x86_64.tar.gz'),
    'piper_windows_amd64.zip': (22477236,
        'f3c58906402b24f3a96d92145f58acba6d86c9b5db896d207f78dc80811efcea',
        'https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip'),
    'uk_UA-ukrainian_tts-medium.onnx': (76735663,
        '7920419ac5f6fd8b6450520f24b52ed5a319cb53dd018fbcd71c9e079cbac84f',
        MODEL_BASE + 'uk_UA-ukrainian_tts-medium.onnx'),
    'uk_UA-ukrainian_tts-medium.onnx.json': (2002,
        '4e96e72917ca9b94edc77d6ccfee03a73f450ba2fc1ca93c2e562bc014e5aa55',
        MODEL_BASE + 'uk_UA-ukrainian_tts-medium.onnx.json'),
    'MODEL_CARD': (266,
        'cb77fd7742b78f3bdfd2457c7ef712cfb153193af3b21325821df4ca8d8030de',
        MODEL_BASE + 'MODEL_CARD'),
    'PIPER_LICENSE': (1071,
        '4cd71dece7037f1d6d93cce7570c57ab75ea9ac566fd4990be2f3ab08d15b47f',
        'https://raw.githubusercontent.com/rhasspy/piper/38917ffd8c0e219c6581d73e07b30ef1d572fce1/LICENSE.md'),
}
EXTRA = ('uk_UA-ukrainian_tts-medium.onnx', 'uk_UA-ukrainian_tts-medium.onnx.json',
         'MODEL_CARD', 'PIPER_LICENSE')
EN_REVISION = '0c9c5d340496a47205a799eb046aab69334a88e9'
EN_BASE = ('https://huggingface.co/rhasspy/piper-voices/resolve/' +
           EN_REVISION + '/en/en_US/ljspeech/medium/')
EN_MODEL = 'en_US-ljspeech-medium.onnx'
# Exact physical files independently admitted in run 48251875007, artifact
# 16257759801. The historical catalog's config length (4969) was stale.
EN_ASSETS = {
    EN_MODEL: (63531379,
        '6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22',
        EN_BASE + EN_MODEL),
    EN_MODEL + '.json': (4972,
        '141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860',
        EN_BASE + EN_MODEL + '.json'),
    'MODEL_CARD': (517,
        'fbee1529c89d36b3fe76d7e9f3f832dce17f44900a52d76a9bda735654766b4d',
        EN_BASE + 'MODEL_CARD'),
}
EN_EXTRA = (EN_MODEL, EN_MODEL + '.json', 'MODEL_CARD', 'PIPER_LICENSE')


def carrier_pack(language):
    if language == 'uk':
        return ASSETS, EXTRA, REVISION, 'rhasspy/uk_UA-ukrainian_tts-medium', 'CC0-1.0', 'uk-UA', 'Ukrainian public three-speaker model', [0, 1, 2], '* License: CC0'
    if language == 'en':
        return {**ASSETS, **EN_ASSETS}, EN_EXTRA, EN_REVISION, 'rhasspy/en_US-ljspeech-medium', 'MIT', 'en-US', 'English public single-speaker model', None, '* License: public domain'
    raise ValueError('Choose a reviewed public Piper carrier language.')


def carrier_settings(executable, extra, locale, voice_name, speaker_ids):
    settings = {'executable': executable, 'model': extra[0], 'config': extra[1],
                'language': locale, 'name': voice_name, 'cli': 'standalone'}
    # PiperEngine's speaker_ids contract applies only to multi-speaker models.
    if speaker_ids is not None:
        settings['speaker_ids'] = speaker_ids
    return settings


MAX_EXPANDED = 512 * 1024**2
MAX_FILES = 4096


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def acquire(name, folder, supplied, *, assets=ASSETS):
    size, digest, url = assets[name]
    target = folder / name
    source = ((supplied / name).open('rb') if supplied is not None
              else urllib.request.urlopen(urllib.request.Request(url, headers={
                  'User-Agent': 'Resonance-public-runtime-qualification/1'}), timeout=120))
    with source as incoming, target.open('xb') as outgoing:
        total = 0
        while block := incoming.read(min(1024 * 1024, size - total + 1)):
            total += len(block)
            if total > size:
                raise ValueError('Pinned asset exceeds its exact recorded size: ' + name)
            outgoing.write(block)
    if total != size or sha(target) != digest:
        raise ValueError('Pinned public asset size or SHA256 mismatch: ' + name)
    return target


def member_name(name):
    if not name.startswith('piper/'):
        raise ValueError('Unexpected public Piper archive root.')
    relative = name[len('piper/'):]
    path = PurePosixPath(relative)
    if (not relative or '\\' in relative or ':' in relative or '\x00' in relative
            or path.is_absolute() or any(part in ('', '.', '..') for part in relative.split('/'))
            or str(path) != relative):
        raise ValueError('Unsafe runtime archive member.')
    return path


def extract(archive, target):
    seen, expanded = set(), 0

    def copy(name, incoming, executable=False):
        nonlocal expanded
        relative = member_name(name)
        key = relative.as_posix().casefold()
        if key in seen or len(seen) >= MAX_FILES:
            raise ValueError('Duplicate runtime member or file limit exceeded.')
        seen.add(key)
        destination = target.joinpath(*relative.parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open('xb') as outgoing:
            while block := incoming.read(1024 * 1024):
                expanded += len(block)
                if expanded > MAX_EXPANDED:
                    raise ValueError('Runtime expansion limit exceeded.')
                outgoing.write(block)
        if executable and os.name != 'nt':
            destination.chmod(0o755)

    if archive.suffix == '.zip':
        with zipfile.ZipFile(archive) as container:
            members = container.infolist()
            if len(members) > MAX_FILES * 2:
                raise ValueError('Runtime archive member limit exceeded.')
            for member in members:
                if member.is_dir():
                    continue
                mode = member.external_attr >> 16
                if stat.S_ISLNK(mode) or member.flag_bits & 1:
                    raise ValueError('Linked or encrypted ZIP runtime member.')
                with container.open(member) as incoming:
                    copy(member.filename, incoming)
    else:
        with tarfile.open(archive, 'r:gz') as container:
            members = container.getmembers()
            if len(members) > MAX_FILES * 2:
                raise ValueError('Runtime archive member limit exceeded.')
            for member in members:
                if member.isdir():
                    continue
                if not (member.isfile() or member.issym() or member.islnk()):
                    raise ValueError('Special runtime archive member.')
                # The exact hash-checked archive is the authority. Resolve its
                # internal links as bytes; never create filesystem links.
                with container.extractfile(member) as incoming:
                    copy(member.name, incoming, executable=bool(member.mode & 0o111))
    return {'archive_members': len(seen), 'expanded_bytes': expanded}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', required=True, type=Path)
    parser.add_argument('--assets-dir', type=Path, help='Use already downloaded, exact pinned public files.')
    parser.add_argument('--language', choices=('uk', 'en'), default='uk')
    parser.add_argument('--accept-english-model-terms', action='store_true',
                        help='Confirm the reviewed English diagnostic model terms; not distribution clearance.')
    args = parser.parse_args(argv)
    if args.language == 'en' and not args.accept_english_model_terms:
        parser.error('Review English model MIT terms and public-domain dataset card, then use --accept-english-model-terms.')
    assets, extra, revision, model_id, license_id, locale, voice_name, speaker_ids, card_marker = carrier_pack(args.language)
    if sys.platform not in ('win32', 'linux'):
        raise SystemExit('This qualification profile supports Windows x64 or Linux x86_64.')
    import platform
    if platform.machine().lower() not in ('amd64', 'x86_64'):
        raise SystemExit('This pinned runtime requires an x86_64 host.')
    target = args.destination.absolute()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.mkdir(exist_ok=False)
    archive_name = 'piper_windows_amd64.zip' if os.name == 'nt' else 'piper_linux_x86_64.tar.gz'
    # A failed preparation retains no completed manifest. Retry with a new
    # destination; the script never overwrites an existing runtime.
    with tempfile.TemporaryDirectory(prefix='piper-public-download-', dir=target.parent) as folder:
        folder = Path(folder)
        selected = {name: acquire(name, folder, args.assets_dir, assets=assets)
                    for name in (archive_name, *extra)}
        archive = extract(selected[archive_name], target)
        for name in extra:
            shutil.copyfile(selected[name], target / name)
    if card_marker not in (target / 'MODEL_CARD').read_text(encoding='utf-8'):
        raise ValueError('The pinned model license card is not the reviewed card.')
    files = {path.relative_to(target).as_posix(): sha(path)
             for path in sorted(target.rglob('*')) if path.is_file()}
    executable = 'piper.exe' if os.name == 'nt' else 'piper'
    if executable not in files:
        raise ValueError('The selected public archive did not contain its native executable.')
    manifest = {'schema_version': 1, 'engine': 'piper', 'model_id': model_id,
        'revision': revision, 'license': license_id, 'license_accepted': True,
        'trusted_weights': True, 'files': files,
        'settings': carrier_settings(executable, extra, locale, voice_name, speaker_ids)}
    manifest_path = target / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
                             encoding='utf-8', newline='\n')
    from carr_library.audio.model_manifest import LocalModelManifest
    report = LocalModelManifest.load(manifest_path, engine='piper').verify(require_complete=True)
    print(json.dumps({'status': 'PASS', 'purpose': 'public-model-source-qualification',
        'manifest': str(manifest_path), 'manifest_sha256': sha(manifest_path),
        'native_executable_sha256': files[executable], **archive, **report,
        'assets': {name: {'size': assets[name][0], 'sha256': assets[name][1], 'url': assets[name][2]}
                   for name in (archive_name, *extra)}, 'inference': 'NOT_RUN'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
