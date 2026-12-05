"""Extract only the hash-pinned NumPy CRT for read-only signature inspection."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import stat
import sys
from zipfile import ZipFile

WHEELS = {
    '2.3.5': 'a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c',
    '2.4.6': '1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147',
}
DLL = 'numpy.libs/msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll'
DLL_HASH = 'a4c2229bdc2a2a630acdc095b4d86008e5c3e3bc7773174354f3da4f5beb9cde'
DLL_SIZE = 575056
MAX_WHEEL = 32 * 1024 * 1024


def admit(path, expected_wheel, expected_dll=DLL_HASH, expected_size=DLL_SIZE):
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_WHEEL + 1)
    if len(raw) > MAX_WHEEL or sha256(raw).hexdigest() != expected_wheel:
        raise ValueError('wheel identity differs')
    with ZipFile(BytesIO(raw)) as archive:
        matches = [member for member in archive.infolist()
                   if member.filename.casefold() == DLL.casefold()]
        if len(matches) != 1:
            raise ValueError('missing or ambiguous exact CRT member')
        member, = matches
        if (member.filename != DLL or member.orig_filename != DLL or member.is_dir()
                or member.external_attr & 0x10 or member.flag_bits & 1
                or (member.create_system == 3 and stat.S_IFMT(member.external_attr >> 16)
                    not in (0, stat.S_IFREG))
                or member.file_size != expected_size):
            raise ValueError('invalid CRT member')
        with archive.open(member) as stream:
            data = stream.read(expected_size + 1)
    if len(data) != expected_size or sha256(data).hexdigest() != expected_dll:
        raise ValueError('CRT bytes differ')
    return data


def main(wheel_root, output):
    output = Path(output)
    if output.exists():
        raise ValueError('diagnostic output must be new')
    records, payload = {}, None
    for version, digest in WHEELS.items():
        name = f'numpy-{version}-cp311-cp311-win_amd64.whl'
        data = admit(Path(wheel_root) / name, digest)
        if payload is not None and payload != data:
            raise ValueError('CRT identities differ across profiles')
        payload = data
        records[version] = {'wheel': name, 'wheel_sha256': digest, 'member': DLL,
                            'sha256': DLL_HASH, 'bytes': len(data)}
    output.mkdir()
    # Fixed local filename, not extraction using an archive-controlled path.
    with (output / 'msvcp140.dll').open('xb') as stream:
        stream.write(payload)
    (output / 'identity.json').write_text(json.dumps(records, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main(*sys.argv[1:])
