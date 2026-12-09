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


def unsigned_descriptors(original):
    """Remove only the optional descriptor signature and repair ZIP offsets."""
    with zipfile.ZipFile(BytesIO(original)) as archive:
        directory = archive.start_dir
        infos = sorted(archive.infolist(), key=lambda i: i.header_offset)
    positions = []
    for info in infos:
        assert info.flag_bits & 8
        name, extra = struct.unpack_from('<HH', original, info.header_offset + 26)
        position = info.header_offset + 30 + name + extra + info.compress_size
        assert original[position:position + 4] == b'PK\x07\x08'
        positions.append(position)
    raw = bytearray(original)
    cursor = directory
    for _ in infos:
        lengths = struct.unpack_from('<3H', raw, cursor + 28)
        offset, = struct.unpack_from('<I', raw, cursor + 42)
        struct.pack_into('<I', raw, cursor + 42,
                         offset - 4 * sum(p < offset for p in positions))
        cursor += 46 + sum(lengths)
    assert raw[cursor:cursor + 4] == b'PK\x05\x06'
    struct.pack_into('<I', raw, cursor + 16, directory - 4 * len(positions))
    for position in reversed(positions):
        del raw[position:position + 4]
    return bytes(raw)


@pytest.mark.parametrize('suffix', tuple(FORMATS))
@pytest.mark.parametrize('zip64', (False, True))
def test_unsigned_descriptors_all_formats(suffix, zip64):
    original = unsigned_descriptors(fixture(suffix, True, zip64))
    with zipfile.ZipFile(BytesIO(original)) as archive:
        assert archive.testzip() is None
    assert validate_office(original, suffix) == FORMATS[suffix][0]


@pytest.mark.parametrize('suffix', tuple(FORMATS))
def test_complete_orphan_record_rejected(suffix):
    original = fixture(suffix, False)
    with zipfile.ZipFile(BytesIO(original)) as archive:
        at = archive.start_dir
    stream = BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr('orphan.txt', b'Unindexed synthetic content')
    other = stream.getvalue()
    with zipfile.ZipFile(BytesIO(other)) as archive:
        orphan = other[:archive.start_dir]
    corrupt = inject_gap(original, at, orphan)
    with zipfile.ZipFile(BytesIO(corrupt)) as archive:
        assert 'orphan.txt' not in archive.namelist()
        assert archive.testzip() is None
    with pytest.raises(ValueError, match='local record extent'):
        validate_office(corrupt, suffix)
