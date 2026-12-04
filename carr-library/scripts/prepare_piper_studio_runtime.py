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
MAX_EXPANDED = 512 * 1024**2
MAX_FILES = 4096


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def acquire(name, folder, supplied):
    size, digest, url = ASSETS[name]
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', required=True, type=Path)
    parser.add_argument('--assets-dir', type=Path, help='Use already downloaded, exact pinned public files.')
    args = parser.parse_args()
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
        selected = {name: acquire(name, folder, args.assets_dir) for name in (archive_name, *EXTRA)}
        archive = extract(selected[archive_name], target)
        for name in EXTRA:
            shutil.copyfile(selected[name], target / name)
    if '* License: CC0' not in (target / 'MODEL_CARD').read_text(encoding='utf-8'):
        raise ValueError('The pinned model license card is not the reviewed CC0 card.')
    files = {path.relative_to(target).as_posix(): sha(path)
             for path in sorted(target.rglob('*')) if path.is_file()}
    executable = 'piper.exe' if os.name == 'nt' else 'piper'
    if executable not in files:
        raise ValueError('The selected public archive did not contain its native executable.')
    manifest = {'schema_version': 1, 'engine': 'piper', 'model_id': 'rhasspy/uk_UA-ukrainian_tts-medium',
        'revision': REVISION, 'license': 'CC0-1.0', 'license_accepted': True,
        'trusted_weights': True, 'files': files,
        'settings': {'executable': executable, 'model': EXTRA[0], 'config': EXTRA[1],
            'language': 'uk-UA', 'name': 'Ukrainian public three-speaker model',
            'speaker_ids': [0, 1, 2], 'cli': 'standalone'}}
    manifest_path = target / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
                             encoding='utf-8', newline='\n')
    from carr_library.audio.model_manifest import LocalModelManifest
    report = LocalModelManifest.load(manifest_path, engine='piper').verify(require_complete=True)
    print(json.dumps({'status': 'PASS', 'purpose': 'public-model-source-qualification',
        'manifest': str(manifest_path), 'manifest_sha256': sha(manifest_path),
        'native_executable_sha256': files[executable], **archive, **report,
        'assets': {name: {'size': ASSETS[name][0], 'sha256': ASSETS[name][1], 'url': ASSETS[name][2]}
                   for name in (archive_name, *EXTRA)}, 'inference': 'NOT_RUN'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
