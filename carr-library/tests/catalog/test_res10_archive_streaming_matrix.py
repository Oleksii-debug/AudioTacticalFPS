"""Independent RES-10 archive admission matrix; exact extracted source only."""
import io
import hashlib
import struct
import zipfile
import pytest
from carr_library.catalog.office_archive import FORMATS, validate_office


class NonSeekable(io.BytesIO):
    def seekable(self):
        return False

    def seek(self, *args):
        raise io.UnsupportedOperation('nonseekable')


def make_archive(suffix, mode=zipfile.ZIP_DEFLATED, streaming=False, zip64=False, extras=(), payload=None):
    stream = NonSeekable() if streaming else io.BytesIO()
    mime, required = FORMATS[suffix]
    with zipfile.ZipFile(stream, 'w', compression=mode) as z:
        for name in sorted(required):
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_STORED if name == 'mimetype' else mode
            data = mime.encode('ascii') if name == 'mimetype' else (payload if payload is not None else '<doc>Україна, English, ľščť</doc>'.encode())
            with z.open(info, 'w', force_zip64=zip64) as member:
                member.write(data)
        for name, data in extras:
            z.writestr(name, data)
    return stream.getvalue()


@pytest.mark.parametrize('suffix', sorted(FORMATS))
@pytest.mark.parametrize('mode', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize('streaming,zip64', [(False,False),(True,False),(False,True),(True,True)])
def test_valid_container(suffix, mode, streaming, zip64):
    data = make_archive(suffix, mode, streaming, zip64)
    sha = hashlib.sha256(data).digest()
    assert validate_office(data, suffix) == FORMATS[suffix][0]
    assert hashlib.sha256(data).digest() == sha


@pytest.mark.parametrize('suffix', sorted(FORMATS))
@pytest.mark.parametrize('damage', ['truncated','crc','encrypted','aliased','traversal','limit'])
def test_damage_and_next_valid(suffix, damage):
    good = make_archive(suffix)
    bad = bytearray(good)
    args = {}
    if damage == 'truncated':
        bad = bad[:-18]
    elif damage == 'crc':
        struct.pack_into('<I', bad, 14, struct.unpack_from('<I', bad, 14)[0] ^ 1)
    elif damage == 'encrypted':
        central = bad.index(b'PK\x01\x02')
        struct.pack_into('<H', bad, 6, struct.unpack_from('<H', bad, 6)[0] | 1)
        struct.pack_into('<H', bad, central+8, struct.unpack_from('<H', bad, central+8)[0] | 1)
    elif damage == 'aliased':
        bad = make_archive(suffix, extras=[('Е\u0301.txt',b'x'),('Е\u0301.TXT',b'y')])
    elif damage == 'traversal':
        bad = make_archive(suffix, extras=[('../outside.txt',b'x')])
    elif damage == 'limit':
        args['max_member'] = 1
    bad = bytes(bad)
    sha = hashlib.sha256(bad).digest()
    with pytest.raises(ValueError):
        validate_office(bad, suffix, **args)
    assert hashlib.sha256(bad).digest() == sha
    assert validate_office(good, suffix) == FORMATS[suffix][0]


@pytest.mark.parametrize('suffix', sorted(FORMATS))
@pytest.mark.parametrize('control', [InterruptedError, TimeoutError])
def test_control_signal(suffix, control, monkeypatch):
    from carr_library.catalog import office_archive
    good = make_archive(suffix)
    failure = control('control signal')
    def interrupt(*args):
        raise failure
    monkeypatch.setattr(office_archive, '_check_member', interrupt)
    with pytest.raises(control) as caught:
        validate_office(good, suffix)
    assert caught.value is failure
