"""Local records must account for every byte after the optional ZIP stub."""
from io import BytesIO
import struct
import zipfile
import pytest
from carr_library.catalog.office_archive import FORMATS, validate_office


class NonSeekable(BytesIO):
    def seekable(self):
        return False

    def seek(self, *args):
        raise OSError('not seekable')


def fixture(suffix, descriptor, zip64=False):
    stream = NonSeekable() if descriptor else BytesIO()
    mime, required = FORMATS[suffix]
    with zipfile.ZipFile(stream, 'w') as archive:
        for name in sorted(required, key=lambda n: (n != 'mimetype', n)):
            info = zipfile.ZipInfo(name)
            if name != 'mimetype':
                info.compress_type = zipfile.ZIP_DEFLATED
            with archive.open(info, 'w', force_zip64=zip64) as member:
                member.write(mime.encode('ascii') if name == 'mimetype' else b'<fixture/>')
        archive.comment = b'valid comment'
    return stream.getvalue()


def inject_gap(original, at, payload):
    with zipfile.ZipFile(BytesIO(original)) as archive:
        directory = archive.start_dir
        count = len(archive.infolist())
    assert at <= directory
    raw = bytearray(original)
    cursor = directory
    for _ in range(count):
        assert raw[cursor:cursor + 4] == b'PK\x01\x02'
        lengths = struct.unpack_from('<3H', raw, cursor + 28)
        offset, = struct.unpack_from('<I', raw, cursor + 42)
        if offset >= at:
            struct.pack_into('<I', raw, cursor + 42, offset + len(payload))
        cursor += 46 + sum(lengths)
    assert raw[cursor:cursor + 4] == b'PK\x05\x06'
    struct.pack_into('<I', raw, cursor + 16, directory + len(payload))
    raw[at:at] = payload
    return bytes(raw)


@pytest.mark.parametrize('suffix', ('.docx', '.epub', '.odt'))
@pytest.mark.parametrize('descriptor', (False, True))
@pytest.mark.parametrize('zip64', (False, True))
def test_exact_extent_valid(suffix, descriptor, zip64):
    original = fixture(suffix, descriptor, zip64)
    assert validate_office(original, suffix) == FORMATS[suffix][0]
    assert validate_office(b'prefix-stub\n' + original, suffix) == FORMATS[suffix][0]


@pytest.mark.parametrize('suffix', ('.docx', '.epub', '.odt'))
@pytest.mark.parametrize('descriptor', (False, True))
@pytest.mark.parametrize('location', ('between', 'before_directory'))
@pytest.mark.parametrize('payload', (b'\x00' * 8, b'PK\x03\x04' + b'\x00' * 26))
def test_unindexed_local_bytes_rejected(suffix, descriptor, location, payload):
    original = fixture(suffix, descriptor)
    with zipfile.ZipFile(BytesIO(original)) as archive:
        at = (sorted(i.header_offset for i in archive.infolist())[1]
              if location == 'between' else archive.start_dir)
    corrupt = inject_gap(original, at, payload)
    # The standard reader still accepts all indexed contents: this is a
    # structural ambiguity, not a CRC failure in an indexed member.
    with zipfile.ZipFile(BytesIO(corrupt)) as archive:
        assert archive.testzip() is None
    with pytest.raises(ValueError, match='local record extent|data descriptor'):
        validate_office(corrupt, suffix)
