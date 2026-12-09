"""A document ZIP must not claim unsupported flag semantics."""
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


def fixture(suffix, method, descriptor=False, zip64=False):
    stream = NonSeekable() if descriptor else BytesIO()
    mime, required = FORMATS[suffix]
    with zipfile.ZipFile(stream, 'w') as archive:
        for name in sorted(required, key=lambda n: (n != 'mimetype', n)) + ['Дані-ľšč.txt']:
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_STORED if name == 'mimetype' else method
            with archive.open(info, 'w', force_zip64=zip64) as member:
                member.write(mime.encode('ascii') if name == 'mimetype' else b'local synthetic content')
    return stream.getvalue()


def set_flags(data, mask, *, local=True, central=True):
    raw = bytearray(data)
    with zipfile.ZipFile(BytesIO(data)) as archive:
        cursor = archive.start_dir
        for info in archive.infolist():
            assert raw[cursor:cursor + 4] == b'PK\x01\x02'
            if info.filename == 'Дані-ľšč.txt':
                flags = info.flag_bits | mask
                if local:
                    struct.pack_into('<H', raw, info.header_offset + 6, flags)
                if central:
                    struct.pack_into('<H', raw, cursor + 8, flags)
                return bytes(raw)
            cursor += 46 + sum(struct.unpack_from('<3H', raw, cursor + 28))
    raise AssertionError('missing fixture member')


@pytest.mark.parametrize('suffix', tuple(FORMATS))
@pytest.mark.parametrize('method', (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED))
@pytest.mark.parametrize('bit', (0, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15))
def test_unsupported_flags_rejected(suffix, method, bit):
    raw = set_flags(fixture(suffix, method), 1 << bit)
    with pytest.raises(ValueError):
        validate_office(raw, suffix)


@pytest.mark.parametrize('suffix', tuple(FORMATS))
@pytest.mark.parametrize('mask', (2, 4, 6))
def test_stored_has_no_deflate_options(suffix, mask):
    raw = set_flags(fixture(suffix, zipfile.ZIP_STORED), mask)
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        assert archive.testzip() is None
    with pytest.raises(ValueError, match='flags'):
        validate_office(raw, suffix)


@pytest.mark.parametrize('suffix', tuple(FORMATS))
@pytest.mark.parametrize('mask', (0, 2, 4, 6))
@pytest.mark.parametrize('descriptor', (False, True))
def test_deflate_options_and_unicode_are_supported(suffix, mask, descriptor):
    raw = set_flags(fixture(suffix, zipfile.ZIP_DEFLATED, descriptor, zip64=True), mask)
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        assert archive.read('Дані-ľšč.txt') == b'local synthetic content'
    assert validate_office(raw, suffix) == FORMATS[suffix][0]


@pytest.mark.parametrize('suffix', tuple(FORMATS))
def test_local_central_flag_disagreement_rejected(suffix):
    raw = set_flags(fixture(suffix, zipfile.ZIP_DEFLATED), 2, central=False)
    with pytest.raises(ValueError, match='flags'):
        validate_office(raw, suffix)
