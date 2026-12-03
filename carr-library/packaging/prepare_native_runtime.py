"""Prepare the reviewed C++ supplement from one local hash-locked download.

Does not download, install, execute or publish a binary. The original Microsoft
licenses are copied unchanged; the package is for the account holder's private
offline installation. Public redistribution requires the applicable grant.
"""
from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import zstandard


HERE = Path(__file__).resolve().parent


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def prepare(package, output):
    package, output = Path(package).absolute(), Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError('Use a new output directory.')
    if any('..' in path.parts for path in (package, output)):
        raise ValueError('Parent traversal is not supported.')
    sys.path.insert(0, str(HERE.parent / 'src'))
    from carr_library.file_publication import publish_directory_no_replace
    from carr_library.native_runtime import (MANIFEST, SOURCE_LOCK_SHA256, MAX_MANIFEST,
                                             MAX_BYTES, _directory, _read_bytes, _unique,
                                             verify_native_runtime)
    _directory(package.parent)
    ancestor = output.parent
    while not ancestor.exists() and not ancestor.is_symlink():
        if ancestor.parent == ancestor:
            raise ValueError('The output must have an existing local ancestor.')
        ancestor = ancestor.parent
    _directory(ancestor)
    source_dir = HERE / 'native-runtime'
    _directory(source_dir)
    lock_raw = _read_bytes(source_dir / 'source-lock.json', MAX_MANIFEST)
    if hashlib.sha256(lock_raw).hexdigest() != SOURCE_LOCK_SHA256:
        raise ValueError('The reviewed source lock changed.')
    lock = json.loads(lock_raw.decode('utf-8'), object_pairs_hook=_unique)
    size = lock['package']['size']
    if type(size) is not int or not 0 < size <= MAX_BYTES:
        raise ValueError('The reviewed package size is invalid.')
    # The archive is small and pinned. Decode precisely the bytes whose hash
    # was admitted, not a second open of a mutable download path.
    package_raw = _read_bytes(package, size)
    if len(package_raw) != size or hashlib.sha256(package_raw).hexdigest() != lock['package']['sha256']:
        raise ValueError('The downloaded package does not match the reviewed publisher checksum.')
    wanted = lock['selected_original_files']
    contents = {}
    with ZipFile(BytesIO(package_raw)) as archive:
        for name in archive.namelist():
            if not name.endswith('.tar.zst'):
                continue
            with archive.open(name) as compressed:
                with zstandard.ZstdDecompressor().stream_reader(compressed) as stream:
                    with tarfile.open(fileobj=stream, mode='r|') as tar:
                        count, total = 0, 0
                        for member in tar:
                            count += 1
                            total += member.size
                            if count > 10000 or total > 64 * 1024 * 1024:
                                raise ValueError('The runtime archive exceeds its extraction limit.')
                            if member.name not in wanted:
                                continue
                            item = wanted[member.name]
                            if (not member.isfile() or member.name in contents
                                    or member.size != item['size']):
                                raise ValueError('Invalid selected runtime archive entry.')
                            data = tar.extractfile(member).read(item['size'] + 1)
                            if len(data) != item['size'] or hashlib.sha256(data).hexdigest() != item['sha256']:
                                raise ValueError('A selected runtime file differs from the reviewed bytes.')
                            contents[member.name] = data
    if set(contents) != set(wanted):
        raise ValueError('The runtime archive is incomplete.')
    output.parent.mkdir(parents=True, exist_ok=True)
    _directory(output.parent)
    with TemporaryDirectory(prefix='carr-native-prepare-', dir=output.parent) as scratch:
        stage = Path(scratch) / 'runtime'
        stage.mkdir()
        for name, data in contents.items():
            target = stage / wanted[name]['destination']
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (stage / 'provenance').mkdir()
        (stage / 'provenance/source-lock.json').write_bytes(lock_raw)
        (stage / 'provenance/pe-compatibility.json').write_bytes(
            _read_bytes(source_dir / 'pe-compatibility.json', MAX_BYTES))
        (stage / 'README.txt').write_bytes(_read_bytes(source_dir / 'README.txt', MAX_BYTES))
        manifest = dict(schema=1, target='Windows x64', use_scope='private-local-installation',
                        source_lock_sha256=SOURCE_LOCK_SHA256,
                        files={p.relative_to(stage).as_posix(): digest(p)
                               for p in stage.rglob('*') if p.is_file()})
        (stage / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n',
                                      encoding='utf-8', newline='\n')
        report = verify_native_runtime(stage)
        publish_directory_no_replace(stage, output)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    arguments = parser.parse_args(argv)
    print(json.dumps(prepare(arguments.package, arguments.output), indent=2))


if __name__ == '__main__':
    main()
