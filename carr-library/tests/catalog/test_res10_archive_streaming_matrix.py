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


from io import BytesIO
from carr_library.catalog import office_archive as office


def make_directory(suffix, zip64, comment=b'', prefix=b''):
    old = zipfile.ZIP64_LIMIT
    try:
        if zip64:
            zipfile.ZIP64_LIMIT = 1
        data = make_archive(suffix, zip64=zip64)
    finally:
        zipfile.ZIP64_LIMIT = old
    data = bytearray(data)
    struct.pack_into('<H', data, len(data) - 2, len(comment))
    return bytes(prefix + data + comment)


def end_at(data):
    return data.rfind(b'PK\x05\x06')


@pytest.mark.parametrize('suffix', sorted(office.FORMATS))
@pytest.mark.parametrize('zip64', [False, True])
@pytest.mark.parametrize('comment,prefix', [(b'',b''),(b'Archive comment',b''),(b'X'*65535,b'prefix')],
                         ids=['no-comment', 'short-comment', 'maximum-comment-with-prefix'])
def test_valid_directory(suffix, zip64, comment, prefix):
    raw = make_directory(suffix, zip64, comment, prefix)
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        assert len(archive.infolist()) == len(office.FORMATS[suffix][1])
    assert office.validate_office(raw, suffix) == office.FORMATS[suffix][0]


@pytest.mark.parametrize('suffix', sorted(office.FORMATS))
@pytest.mark.parametrize('zip64', [False, True])
@pytest.mark.parametrize('kind', ['low_count','high_count','disk_count','disk','start_disk'])
def test_reject_false_directory_receipt(suffix, zip64, kind):
    good = make_directory(suffix, zip64, b'comment')
    raw = bytearray(good)
    end = end_at(raw)
    count = len(office.FORMATS[suffix][1])
    if zip64:
        pos = end - 76
        if kind in ('low_count','high_count'):
            claimed = count + (-1 if kind == 'low_count' else 1)
            struct.pack_into('<QQ', raw, pos+24, claimed, claimed)
        elif kind == 'disk_count':
            struct.pack_into('<Q', raw, pos+24, count+1)
        else:
            struct.pack_into('<I', raw, pos+(16 if kind=='disk' else 20), 1)
    else:
        if kind in ('low_count','high_count'):
            claimed = count + (-1 if kind == 'low_count' else 1)
            struct.pack_into('<HH', raw, end+8, claimed, claimed)
        elif kind == 'disk_count':
            struct.pack_into('<H', raw, end+8, count+1)
        else:
            struct.pack_into('<H', raw, end+(4 if kind=='disk' else 6), 1)
    # The standard reader currently ignores the false receipt.
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        assert len(archive.infolist()) == count
    with pytest.raises(ValueError):
        office.validate_office(bytes(raw), suffix)
    assert office.validate_office(good, suffix) == office.FORMATS[suffix][0]


@pytest.mark.parametrize('suffix', sorted(office.FORMATS))
@pytest.mark.parametrize('zip64', [False, True])
def test_member_budget_before_zipfile(suffix, zip64, monkeypatch):
    raw = make_directory(suffix, zip64)
    count = len(office.FORMATS[suffix][1])
    def forbidden(*args, **kwargs):
        pytest.fail('ZipFile constructed before member budget admission')
    monkeypatch.setattr(office.zipfile, 'ZipFile', forbidden)
    with pytest.raises(ValueError):
        office.validate_office(raw, suffix, max_members=count-1)


@pytest.mark.parametrize('suffix', sorted(office.FORMATS))
@pytest.mark.parametrize('zip64', [False, True])
@pytest.mark.parametrize('kind', ['comment','record_disk','record_name'])
def test_reject_directory_metadata(suffix, zip64, kind):
    good = make_directory(suffix, zip64, b'comment')
    raw = bytearray(good)
    end = end_at(raw)
    if kind == 'comment':
        struct.pack_into('<H', raw, end+20, 6)
    else:
        start = struct.unpack_from('<Q', raw, end-76+48)[0] if zip64 else struct.unpack_from('<I', raw, end+16)[0]
        if kind == 'record_disk':
            struct.pack_into('<H', raw, start+34, 1)
        else:
            struct.pack_into('<H', raw, start+28, 65535)
    with pytest.raises(ValueError):
        office.validate_office(bytes(raw), suffix)
    assert office.validate_office(good, suffix) == office.FORMATS[suffix][0]


@pytest.mark.parametrize('suffix', sorted(office.FORMATS))
@pytest.mark.parametrize('kind', ['legacy_count','locator_offset','locator_disks','record_size'])
def test_reject_zip64_metadata(suffix, kind):
    good = make_directory(suffix, True)
    raw = bytearray(good)
    end = end_at(raw)
    if kind == 'legacy_count':
        count = len(office.FORMATS[suffix][1]) + 1
        struct.pack_into('<HH', raw, end+8, count, count)
    elif kind == 'locator_offset':
        pos = struct.unpack_from('<Q', raw, end-12)[0]
        struct.pack_into('<Q', raw, end-12, pos+1)
    elif kind == 'locator_disks':
        struct.pack_into('<I', raw, end-4, 0)
    else:
        struct.pack_into('<Q', raw, end-72, 45)
    with pytest.raises(ValueError):
        office.validate_office(bytes(raw), suffix)
    assert office.validate_office(good, suffix) == office.FORMATS[suffix][0]
