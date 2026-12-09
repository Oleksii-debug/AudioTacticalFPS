"""Check local and central ZIP extra field boundaries before document parsing."""
from io import BytesIO
import struct
import zipfile

import pytest

from carr_library.catalog.office_archive import FORMATS, validate_office


FORMATS_UNDER_TEST = ('.docx', '.epub', '.odt')
EXTRA = struct.pack('<HH4s', 0xCAFE, 4, b'test')


def archive_bytes(suffix, *, zip64=False):
    mime, required = FORMATS[suffix]
    target = next(name for name in sorted(required) if name != 'mimetype')
    stream = BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        for name in sorted(required, key=lambda value: (value != 'mimetype', value)):
            info = zipfile.ZipInfo(name)
            if name == 'mimetype':
                archive.writestr(info, mime.encode('ascii'))
                continue
            info.compress_type = zipfile.ZIP_DEFLATED
            if name == target:
                info.extra = EXTRA
            with archive.open(info, 'w', force_zip64=zip64) as member:
                member.write(b'<fixture/>')
    return stream.getvalue(), target


def extra_offset(raw, target, location):
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        info = archive.getinfo(target)
        if location == 'local':
            name_length, extra_length = struct.unpack_from('<HH', raw, info.header_offset + 26)
            assert extra_length == len(EXTRA)
            return info.header_offset + 30 + name_length
        cursor = archive.start_dir
        for _ in archive.infolist():
            assert raw[cursor:cursor + 4] == b'PK\x01\x02'
            name_length, extra_length, comment_length = struct.unpack_from('<HHH', raw, cursor + 28)
            name = raw[cursor + 46:cursor + 46 + name_length]
            if name == target.encode('ascii'):
                assert extra_length == len(EXTRA)
                return cursor + 46 + name_length
            cursor += 46 + name_length + extra_length + comment_length
    raise AssertionError('target not found')


@pytest.mark.parametrize('suffix', FORMATS_UNDER_TEST)
@pytest.mark.parametrize('location', ('local', 'central'))
@pytest.mark.parametrize('malformed', ('partial_header', 'oversized_payload', 'duplicate_zip64'))
def test_extra_fields_fail_closed(suffix, location, malformed):
    original, target = archive_bytes(suffix)
    raw = bytearray(original)
    offset = extra_offset(raw, target, location)
    if malformed == 'partial_header':
        raw[offset:offset + 8] = struct.pack('<HH3sB', 0xCAFE, 3, b'abc', 0)
    elif malformed == 'oversized_payload':
        struct.pack_into('<H', raw, offset + 2, 9)
    else:
        raw[offset:offset + 8] = struct.pack('<4H', 1, 0, 1, 0)
    with pytest.raises(ValueError):
        validate_office(bytes(raw), suffix)


@pytest.mark.parametrize('suffix', FORMATS_UNDER_TEST)
@pytest.mark.parametrize('zip64', (False, True))
def test_valid_unknown_extra_and_zip64(suffix, zip64, tmp_path):
    original, _ = archive_bytes(suffix, zip64=zip64)
    path = tmp_path / ('Документ_ľščť' + suffix)
    path.write_bytes(original)
    assert validate_office(path.read_bytes(), suffix) == FORMATS[suffix][0]
    assert path.read_bytes() == original
