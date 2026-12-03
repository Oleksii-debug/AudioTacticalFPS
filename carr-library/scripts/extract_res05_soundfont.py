"""Extract only the two reviewed TimGM6mb files from the pinned Debian archive.

The native Windows test must not depend on 7-Zip's nested archive auto-opening.
No external archiver, shell, or tar extraction to arbitrary paths is used.
"""
import argparse
import hashlib
import io
from pathlib import Path
import tarfile

ARCHIVE_SIZE = 5426644
ARCHIVE_SHA256 = '034abdfb296d9353433513dad5dbdcab46425ee6008fc02fe7039b46e75edc54'
ASSETS = {
    'usr/share/sounds/sf2/TimGM6mb.sf2': (5969788, 'c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854'),
    'usr/share/doc/timgm6mb-soundfont/copyright': (2307, '6ef01652619cf29b289a9403cd2ab59550fa3e2c30844c67292eea5421f993e9'),
}


def data_member(archive):
    if not archive.startswith(b'!<arch>\n'):
        raise ValueError('Expected a Debian ar archive.')
    position = 8
    payload = None
    while position < len(archive):
        header = archive[position:position + 60]
        if len(header) != 60 or header[58:] != b'`\n':
            raise ValueError('Invalid Debian member header.')
        name = header[:16].decode('ascii').strip().removesuffix('/')
        size_text = header[48:58].strip()
        if not size_text.isdigit():
            raise ValueError('Invalid Debian member size.')
        size = int(size_text)
        start = position + 60
        end = start + size
        position = end + (size % 2)
        if position > len(archive) or (size % 2 and archive[end:position] != b'\n'):
            raise ValueError('Truncated or malformed Debian member.')
        if name == 'data.tar.xz':
            if payload is not None:
                raise ValueError('Duplicate Debian data member.')
            payload = archive[start:end]
    if payload is None:
        raise ValueError('Missing Debian data member.')
    return payload


def reviewed_files(payload):
    result = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode='r:xz') as archive:
        for member in archive:
            name = member.name.removeprefix('./')
            if name not in ASSETS:
                continue
            size, digest = ASSETS[name]
            if name in result or not member.isfile() or member.size != size:
                raise ValueError('Invalid or duplicate reviewed SoundFont asset.')
            with archive.extractfile(member) as stream:
                data = stream.read(size + 1)
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('Reviewed SoundFont asset hash mismatch.')
            result[name] = data
    if result.keys() != ASSETS.keys():
        raise ValueError('Missing reviewed SoundFont asset.')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    with args.archive.open('rb') as stream:
        archive = stream.read(ARCHIVE_SIZE + 1)
    if len(archive) != ARCHIVE_SIZE or hashlib.sha256(archive).hexdigest() != ARCHIVE_SHA256:
        raise ValueError('Pinned Debian archive identity mismatch.')
    files = reviewed_files(data_member(archive))
    for name, data in files.items():
        destination = args.destination / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open('xb') as stream:
            stream.write(data)
    print('Verified both pinned SoundFont assets.')


if __name__ == '__main__':
    main()
