"""Synthetic, complete ZIP receipt regressions; no private document data."""
from io import BytesIO
import struct
import zipfile
import zlib

import pytest
from carr_library.catalog import office_archive as office


class NonSeekable(BytesIO):
    def seek(self, *args):
        raise OSError('stream is not seekable')


def markers(suffix):
    mime, required = office.FORMATS[suffix]
    return {name: mime.encode('ascii') if name == 'mimetype' else b'<fixture/>'
            for name in sorted(required)}


def deflate(payload):
    encoder = zlib.compressobj(wbits=-15)
    return encoder.compress(payload) + encoder.flush()


def genuine(suffix, mode, stream=False, zip64=False):
    out = NonSeekable() if stream else BytesIO()
    with zipfile.ZipFile(out, 'w', compression=mode) as archive:
        for name, value in markers(suffix).items():
            archive.writestr(name, value, compress_type=zipfile.ZIP_STORED if name == 'mimetype' else mode)
        archive.writestr('Розділ/', b'')
        with archive.open('Розділ/ґанок-ď.txt', 'w', force_zip64=zip64) as member:
            member.write(('ґанок, їжак, ďateľ\n' * 18000).encode())
    return out.getvalue()


@pytest.mark.parametrize('suffix', sorted(office.FORMATS))
@pytest.mark.parametrize('mode', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize('stream,zip64', [(False, False), (False, True), (True, False), (True, True)])
def test_ordinary_unicode_archive(suffix, mode, stream, zip64):
    data = genuine(suffix, mode, stream, zip64)
    assert office.validate_office(data, suffix) == office.FORMATS[suffix][0]


def raw_archive(suffix, *, name='payload.txt', actual=b'visible', declared=None,
                mode=8, compressed=None, local_flags=None, local_method=None,
                local_crc=None, descriptor=None, central_flags=0):
    """Construct an independently specified local and central ZIP receipt."""
    local, central = bytearray(), bytearray()
    entries = [(n, v, v, 0, v, 0, None, None, None, None) for n,v in markers(suffix).items()]
    declared = actual if declared is None else declared
    compressed = (deflate(actual) if mode == 8 else actual) if compressed is None else compressed
    entries.append((name, actual, declared, mode, compressed, central_flags,
                    local_flags, local_method, local_crc, descriptor))
    for n, actual, visible, method, packed, flags, lflags, lmethod, lcrc, dd in entries:
        n = n.encode('ascii')
        crc = zlib.crc32(visible)
        offset = len(local)
        sizes = (0, 0) if flags & 8 else (len(packed), len(visible))
        local.extend(struct.pack('<I5H3I2H', 0x04034b50, 20, flags if lflags is None else lflags,
                                 method if lmethod is None else lmethod, 0, 0,
                                 (0 if flags & 8 else crc) if lcrc is None else lcrc,
                                 *sizes, len(n), 0))
        local.extend(n + packed + (dd or b''))
        central.extend(struct.pack('<I6H3I5H2I', 0x02014b50, 20, 20, flags, method, 0, 0,
                                   crc, len(packed), len(visible), len(n), 0, 0, 0, 0, 0, offset))
        central.extend(n)
    end = struct.pack('<I4H2IH', 0x06054b50, 0, 0, len(entries), len(entries), len(central), len(local), 0)
    return bytes(local + central + end)


@pytest.mark.parametrize('suffix', ['.docx', '.epub', '.odt'])
@pytest.mark.parametrize('kwargs', [
    {'actual': b'visible-hidden', 'declared': b'visible'},
    {'actual': b'visible-hidden', 'declared': b'visible', 'mode': 0},
    {'actual': b'nonempty', 'declared': b'', 'name': 'directory/'},
    {'compressed': deflate(b'visible') + b'extra'},
    {'compressed': deflate(b'visible')[:-1]},
    {'local_flags': 1},
    {'local_method': 0},
    {'local_crc': 123},
    {'central_flags': 8, 'descriptor': b''},
    {'central_flags': 8, 'descriptor': b'PK\x07\x08' + b'\x00' * 12},
])
def test_reject_inconsistent_receipt(suffix, kwargs):
    with pytest.raises(ValueError):
        office.validate_office(raw_archive(suffix, **kwargs), suffix)


@pytest.mark.parametrize('signed', [False, True])
def test_accept_correct_optional_descriptor(signed):
    payload = b'visible'
    receipt = struct.pack('<III', zlib.crc32(payload), len(deflate(payload)), len(payload))
    data = raw_archive('.docx', central_flags=8, descriptor=(b'PK\x07\x08' if signed else b'') + receipt)
    assert office.validate_office(data, '.docx') == office.FORMATS['.docx'][0]


@pytest.mark.parametrize('limit', ['max_member', 'max_expanded', 'max_members'])
@pytest.mark.parametrize('value', [True, 1.5, 1000000.0])
def test_limit_is_integral(limit, value):
    data = raw_archive('.docx')
    with pytest.raises(ValueError, match='invalid limit'):
        office.validate_office(data, '.docx', **{limit: value})


@pytest.mark.parametrize('error', [InterruptedError, TimeoutError])
def test_control_signal_preserved(monkeypatch, error):
    data = raw_archive('.docx')
    expected = error('stop')
    def stop(*args, **kwargs):
        raise expected
    monkeypatch.setattr(zipfile.ZipFile, 'open', stop)
    with pytest.raises(error) as got:
        office.validate_office(data, '.docx')
    assert got.value is expected
