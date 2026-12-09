"""Synthetic archives: these tests never contain or qualify real model weights."""
import hashlib
import importlib.util
from pathlib import Path
import json
import stat
import zipfile

import pytest
# Load the standalone acceptance utility without modifying sys.path or
# importing the production application.
SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'res09_argos_archive_evidence.py'
SPEC = importlib.util.spec_from_file_location('res09_argos_archive_evidence', SCRIPT)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)
CANDIDATES, inspect_archive, main = audit.CANDIDATES, audit.inspect_archive, audit.main


def package(tmp_path, direction='en-uk', *, prefix='package/', overrides=None, extra=(), remove=()):
    source, target, version, runtime = CANDIDATES[direction]
    meta = dict(from_code=source, to_code=target, package_version=version, argos_version=runtime)
    meta.update(overrides or {})
    files = {'metadata.json': json.dumps(meta).encode(), 'model/model.bin': b'synthetic weights',
             'sentencepiece.model': b'synthetic tokenizer', 'README.md': b'Synthetic notice'}
    path = tmp_path / f'{direction}.argosmodel'
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            if name not in remove:
                z.writestr(prefix + name, data)
        for name, data in extra:
            if isinstance(name, str):
                # Preserve unsafe raw names on Windows too, following the
                # source-wheel fixture; ZipInfo otherwise normalizes '\\'.
                info = zipfile.ZipInfo('fixture-placeholder')
                info.filename = info.orig_filename = name
                info.compress_type = zipfile.ZIP_DEFLATED
                name = info
            z.writestr(name, data)
    return path


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('prefix', ['', 'package/'])
def test_exact_candidate_hashes(tmp_path, direction, prefix):
    path = package(tmp_path, direction, prefix=prefix)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    result = inspect_archive(path, direction, sha)
    assert result['archive_sha256'] == sha and result['archive_identity'] == 'PIN_MATCH'
    assert result['archive_bytes'] == path.stat().st_size
    assert len(result['files']) == 4
    assert result['candidate_notice_paths'] == ['README.md']
    for row in result['files']:
        with zipfile.ZipFile(path) as z:
            raw = z.read(prefix + row['path'])
        assert row['sha256'] == hashlib.sha256(raw).hexdigest()
        assert row['bytes'] == len(raw)
    assert result['rights'] == 'REVIEW_REQUIRED'
    assert result['inference'] == 'NOT_RUN'
    assert result['server_loaded_weights'] == 'NOT_ATTESTED'
    assert result['distribution'] == 'NOT_CLEARED'
    assert inspect_archive(path, direction)['archive_identity'] == 'MEASURED_UNPINNED'


@pytest.mark.parametrize('override', [{'from_code':'de'}, {'to_code':'fr'}, {'package_version':'9'},
                                     {'argos_version':'9'}, {'type':'speech'}])
def test_reject_wrong_exact_metadata(tmp_path, override):
    path = package(tmp_path, overrides=override)
    with pytest.raises(ValueError, match='direction/version'):
        inspect_archive(path, 'en-uk')


def test_pin_mismatch(tmp_path):
    with pytest.raises(ValueError, match='does not match'):
        inspect_archive(package(tmp_path), 'en-uk', '0'*64)


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'package/../escape', 'package\\evil',
                                 'C:drive', 'Package/other', 'package/MODEL/other', 'other/file',
                                 'package/model/model.bin/child'])
def test_refuse_unsafe_or_conflicting_archive_names(tmp_path, name):
    path = package(tmp_path, extra=[(name, b'x')])
    with zipfile.ZipFile(path) as z:
        assert z.infolist()[-1].orig_filename == name
    with pytest.raises(ValueError):
        inspect_archive(path, 'en-uk')


def test_refuse_symlink(tmp_path):
    info = zipfile.ZipInfo('package/link')
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError, match='Non-regular'):
        inspect_archive(package(tmp_path, extra=[(info,b'target')]), 'en-uk')


@pytest.mark.parametrize('missing', ['metadata.json', 'model/model.bin', 'sentencepiece.model'])
def test_reject_missing_components(tmp_path, missing):
    with pytest.raises(ValueError):
        inspect_archive(package(tmp_path, remove=[missing]), 'en-uk')


def test_missing_notices_do_not_clear_rights(tmp_path):
    result = inspect_archive(package(tmp_path, remove=['README.md']), 'en-uk')
    assert result['candidate_notice_paths'] == []
    assert result['rights'] == 'REVIEW_REQUIRED'


def test_cli_two_directions_and_no_inference_claim(tmp_path, capsys):
    en = package(tmp_path, 'en-uk')
    uk = package(tmp_path, 'uk-en')
    assert main(['--en-uk',str(en),'--uk-en',str(uk)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert [row['direction'] for row in result['packages']] == ['en-uk','uk-en']
    assert all(row['inference'] == 'NOT_RUN' for row in result['packages'])


def test_cli_fails_closed_without_partial_report(tmp_path, capsys):
    en = package(tmp_path, 'en-uk')
    uk = package(tmp_path, 'uk-en', overrides={'to_code':'de'})
    with pytest.raises(SystemExit) as exc:
        main(['--en-uk',str(en),'--uk-en',str(uk)])
    assert exc.value.code == 2
    assert capsys.readouterr().out == ''


def test_duplicate_metadata_key_rejected(tmp_path):
    path = package(tmp_path)
    # Replace the metadata while retaining the other package members.
    raw = b'{"from_code":"en","from_code":"de","to_code":"uk","package_version":"1.4","argos_version":"1.4"}'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('metadata.json', raw)
        z.writestr('model/model.bin', b'x')
        z.writestr('sentencepiece.model', b'y')
    with pytest.raises(ValueError, match='Duplicate metadata'):
        inspect_archive(path, 'en-uk')


def test_size_and_member_limits(tmp_path, monkeypatch):
    path = package(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(audit, 'MAX_ARCHIVE', path.stat().st_size - 1)
        with pytest.raises(ValueError, match='bounded regular file'):
            inspect_archive(path, 'en-uk')
    with monkeypatch.context() as m:
        m.setattr(audit, 'MAX_FILES', 3)
        with pytest.raises(ValueError, match='member count'):
            inspect_archive(path, 'en-uk')
    with monkeypatch.context() as m:
        m.setattr(audit, 'MAX_UNPACKED', 8)
        with pytest.raises(ValueError, match='expanded size'):
            inspect_archive(path, 'en-uk')
    with monkeypatch.context() as m:
        m.setattr(audit, 'MAX_METADATA', 8)
        with pytest.raises(ValueError, match='Oversized package metadata'):
            inspect_archive(path, 'en-uk')


def test_duplicate_member_rejected(tmp_path):
    with pytest.warns(UserWarning, match='Duplicate name'):
        path = package(tmp_path, extra=[('package/metadata.json', b'{}')])
    with pytest.raises(ValueError, match='Duplicate or case-colliding'):
        inspect_archive(path, 'en-uk')


def test_archive_inspection_read_only(tmp_path):
    path = package(tmp_path)
    original = path.read_bytes()
    names = set(tmp_path.iterdir())
    inspect_archive(path, 'en-uk')
    assert path.read_bytes() == original
    assert set(tmp_path.iterdir()) == names


@pytest.mark.parametrize('path', [r'\\server\share\model.argosmodel', '//server/share/model.argosmodel'])
def test_explicit_network_path_rejected_before_access(path, monkeypatch):
    def forbidden(*args):
        pytest.fail('Network path must be rejected before filesystem access.')
    monkeypatch.setattr(Path, 'lstat', forbidden)
    monkeypatch.setattr(audit.os, 'open', forbidden)
    with pytest.raises(ValueError, match='UNC/network'):
        inspect_archive(path, 'en-uk')


@pytest.mark.parametrize('name', [
    'package/CON', 'package/con.txt', 'package/AUX.json', 'package/NUL',
    'package/PRN.dat', 'package/COM1.bin', 'package/LPT9.txt',
    'package/COM\u00b9.txt', 'package/LPT\u00b2', 'package/CONIN$', 'package/CONOUT$',
    'package/aux .txt', 'package/NUL/child', 'package/model./child',
    'package/model /child', 'package/readme.', 'package/readme ',
    'package/a<b', 'package/a>b', 'package/a"b', 'package/a|b',
    'package/a?b', 'package/a*b', 'package/folder//',
])
def test_refuse_windows_invalid_names(tmp_path, name):
    with pytest.raises(ValueError):
        inspect_archive(package(tmp_path, extra=[(name, b'' if name.endswith('/') else b'x')]), 'en-uk')


@pytest.mark.parametrize('name,data', [
    ('outside/', b''),
    ('package/model/model.bin/child/', b''),
    ('package/hidden/', b'payload not represented in evidence'),
])
def test_refuse_unaccounted_directory_members(tmp_path, name, data):
    with pytest.raises(ValueError):
        inspect_archive(package(tmp_path, extra=[(name, data)]), 'en-uk')


def test_accept_explicit_empty_package_directories(tmp_path):
    path = package(tmp_path, extra=[('package/', b''), ('package/model/', b''),
                                   ('package/empty/', b''), ('package/com10.txt', b'x')])
    result = inspect_archive(path, 'en-uk')
    assert len(result['files']) == 5
    assert result['inference'] == 'NOT_RUN'


def test_refuse_symlinked_ancestor(tmp_path):
    real = tmp_path / 'real'
    real.mkdir()
    model = package(real)
    alias = tmp_path / 'alias'
    try:
        alias.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip('Creating a directory symlink requires local permission.')
    with pytest.raises(ValueError, match='[Ll]ink|[Rr]eparse'):
        inspect_archive(alias / model.name, 'en-uk')


def test_refuse_replaced_path_during_hash(tmp_path, monkeypatch):
    import os
    if os.name == 'nt':
        pytest.skip('Replacing an open file depends on Windows sharing flags.')
    path = package(tmp_path)
    other = tmp_path / 'other'
    other.mkdir()
    replacement = package(other, extra=[('package/new', b'other bytes')])
    original = audit.file_digest
    calls = 0

    def swap(stream, maximum):
        nonlocal calls
        result = original(stream, maximum)
        calls += 1
        if calls == 1:
            replacement.replace(path)
        return result

    monkeypatch.setattr(audit, 'file_digest', swap)
    with pytest.raises(ValueError, match='changed|identity'):
        inspect_archive(path, 'en-uk')


def test_refuse_replaced_path_before_first_read(tmp_path, monkeypatch):
    import os
    path = package(tmp_path)
    other = tmp_path / 'other'
    other.mkdir()
    replacement = package(other, extra=[('package/new', b'other bytes')])
    original_path_open, original_os_open = Path.open, os.open
    swapped = False

    def swap(selected):
        nonlocal swapped
        if Path(selected) == path and not swapped:
            swapped = True
            replacement.replace(path)

    def path_open(self, *args, **kwargs):
        swap(self)
        return original_path_open(self, *args, **kwargs)

    def os_open(selected, *args, **kwargs):
        swap(selected)
        return original_os_open(selected, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', path_open)
    monkeypatch.setattr(os, 'open', os_open)
    with pytest.raises(ValueError, match='changed|identity'):
        inspect_archive(path, 'en-uk')
    assert swapped


@pytest.mark.parametrize('defect', ['local_name', 'crc', 'stored_payload'])
def test_refuse_malformed_empty_directory(tmp_path, defect):
    import struct
    path = package(tmp_path, extra=[('package/empty/', b'')])
    with zipfile.ZipFile(path) as z:
        offset = z.getinfo('package/empty/').header_offset
        central = z.start_dir
    raw = bytearray(path.read_bytes())
    while raw[central:central + 4] == b'PK\x01\x02':
        name_len, extra_len, comment_len = struct.unpack_from('<HHH', raw, central + 28)
        if raw[central + 46:central + 46 + name_len] == b'package/empty/':
            break
        central += 46 + name_len + extra_len + comment_len
    else:
        pytest.fail('Missing central directory fixture entry.')
    if defect == 'local_name':
        raw[offset + 30:offset + 44] = b'package/other/'
    elif defect == 'crc':
        struct.pack_into('<I', raw, central + 16, 1)
    else:
        # Claim stored compression with nonzero compressed length, while the
        # declared expanded directory size remains zero.
        struct.pack_into('<H', raw, central + 10, zipfile.ZIP_STORED)
        struct.pack_into('<H', raw, offset + 8, zipfile.ZIP_STORED)
    path.write_bytes(raw)
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        inspect_archive(path, 'en-uk')


def test_linked_ancestor_rejected_before_touching_child(tmp_path, monkeypatch):
    real = tmp_path / 'real'
    real.mkdir()
    model = package(real)
    alias = tmp_path / 'alias'
    try:
        alias.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip('Creating a directory symlink requires local permission.')
    original_lstat = Path.lstat

    def no_child(self, *args, **kwargs):
        if alias in self.parents:
            pytest.fail('A linked ancestor must be rejected before touching its child.')
        return original_lstat(self, *args, **kwargs)

    monkeypatch.setattr(Path, 'lstat', no_child)
    with pytest.raises(ValueError, match='[Ll]ink|[Rr]eparse'):
        inspect_archive(alias / model.name, 'en-uk')


def _zip_offsets(raw, name):
    import io
    import struct
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        info = z.getinfo(name)
        local, central = info.header_offset, z.start_dir
    while raw[central:central + 4] == b'PK\x01\x02':
        name_len, extra_len, comment_len = struct.unpack_from('<HHH', raw, central + 28)
        if raw[central + 46:central + 46 + name_len] == name.encode():
            break
        central += 46 + name_len + extra_len + comment_len
    else:
        pytest.fail('Missing central directory fixture entry.')
    name_len, extra_len = struct.unpack_from('<HH', raw, local + 26)
    return info, local, central, local + 30 + name_len + extra_len


def _alter_member(path, name, defect):
    import struct
    import zlib
    raw = bytearray(path.read_bytes())
    info, local, central, data = _zip_offsets(raw, name)
    if defect == 'truncated_output':
        with zipfile.ZipFile(path) as z:
            prefix = z.read(name)[:3]
        for start, crc_at, length_at in ((local, 14, 22), (central, 16, 24)):
            struct.pack_into('<I', raw, start + crc_at, zlib.crc32(prefix))
            struct.pack_into('<I', raw, start + length_at, len(prefix))
    elif defect == 'hidden_directory_data':
        for start, crc_at, length_at in ((local, 14, 22), (central, 16, 24)):
            struct.pack_into('<I', raw, start + crc_at, 0)
            struct.pack_into('<I', raw, start + length_at, 0)
    elif defect == 'trailing_deflate':
        c = zlib.compressobj(wbits=-15)
        prefix = b'x'
        compressed = c.compress(prefix) + c.flush()
        assert len(compressed) < info.compress_size
        raw[data:data + info.compress_size] = compressed + b'X' * (info.compress_size - len(compressed))
        for start, crc_at, length_at in ((local, 14, 22), (central, 16, 24)):
            struct.pack_into('<I', raw, start + crc_at, zlib.crc32(prefix))
            struct.pack_into('<I', raw, start + length_at, len(prefix))
    elif defect == 'missing_deflate_end':
        assert info.compress_size > 1
        struct.pack_into('<I', raw, local + 18, info.compress_size - 1)
        struct.pack_into('<I', raw, central + 20, info.compress_size - 1)
    elif defect == 'local_method':
        struct.pack_into('<H', raw, local + 8, zipfile.ZIP_STORED)
    elif defect == 'local_flags':
        struct.pack_into('<H', raw, local + 6, info.flag_bits ^ 0x800)
    else:
        pytest.fail('Unknown fixture mutation.')
    path.write_bytes(raw)


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('defect', ['truncated_output', 'trailing_deflate', 'missing_deflate_end',
                                    'local_method', 'local_flags'])
def test_refuse_inconsistent_compressed_file(tmp_path, direction, defect):
    path = package(tmp_path, direction)
    _alter_member(path, 'package/README.md', defect)
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        inspect_archive(path, direction)


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
def test_refuse_hidden_deflated_directory_data(tmp_path, direction):
    path = package(tmp_path, direction, extra=[('package/hidden/', b'payload inside deflate')])
    _alter_member(path, 'package/hidden/', 'hidden_directory_data')
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        inspect_archive(path, direction)


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
def test_refuse_inconsistent_stored_file_length(tmp_path, direction):
    info = zipfile.ZipInfo('package/extra.bin')
    info.compress_type = zipfile.ZIP_STORED
    path = package(tmp_path, direction, extra=[(info, b'long stored payload')])
    _alter_member(path, info.filename, 'truncated_output')
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        inspect_archive(path, direction)


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize('size', [0, 1, 257, 1024**2, 1024**2 + 1, 3 * 1024**2 + 7])
def test_exact_stream_hashes_across_chunk_boundaries(tmp_path, direction, compression, size):
    info = zipfile.ZipInfo('package/extra.bin')
    info.compress_type = compression
    data = (b'\x00\xffabcdefghijk' * (size // 13 + 1))[:size]
    path = package(tmp_path, direction, extra=[(info, data)])
    result = inspect_archive(path, direction)
    row = next(r for r in result['files'] if r['path'] == 'extra.bin')
    assert row['bytes'] == size
    assert row['sha256'] == hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('field,offset', [('crc',14), ('compressed_size',18), ('expanded_size',22)])
def test_refuse_local_header_receipt_mismatch(tmp_path, direction, field, offset):
    import struct
    path = package(tmp_path, direction)
    raw = bytearray(path.read_bytes())
    _, local, _, _ = _zip_offsets(raw, 'package/README.md')
    value, = struct.unpack_from('<I', raw, local + offset)
    struct.pack_into('<I', raw, local + offset, value ^ 1)
    path.write_bytes(raw)
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        inspect_archive(path, direction)


def _streaming_package(tmp_path, direction, compression, force_zip64):
    import io
    class Unseekable(io.BytesIO):
        def seekable(self):
            return False
        def seek(self, *args):
            raise io.UnsupportedOperation('fixture writes data descriptors')
    original = package(tmp_path, direction)
    buffer = Unseekable()
    with zipfile.ZipFile(original) as before, zipfile.ZipFile(buffer, 'w', compression=compression) as after:
        for name in before.namelist():
            with after.open(name, 'w', force_zip64=force_zip64) as output:
                output.write(before.read(name))
    original.write_bytes(buffer.getvalue())
    return original


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize('force_zip64', [False, True])
def test_accept_streaming_descriptors(tmp_path, direction, compression, force_zip64):
    path = _streaming_package(tmp_path, direction, compression, force_zip64)
    result = inspect_archive(path, direction)
    assert result['inference'] == 'NOT_RUN'
    assert len(result['files']) == 4


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize('force_zip64', [False, True])
@pytest.mark.parametrize('field', ['crc', 'compressed_size', 'expanded_size'])
def test_refuse_data_descriptor_mismatch(tmp_path, direction, compression, force_zip64, field):
    import struct
    path = _streaming_package(tmp_path, direction, compression, force_zip64)
    raw = bytearray(path.read_bytes())
    info, _, _, data = _zip_offsets(raw, 'package/README.md')
    start = data + info.compress_size
    assert raw[start:start + 4] == b'PK\x07\x08'
    offset = {'crc': 4, 'compressed_size': 8, 'expanded_size': 16 if force_zip64 else 12}[field]
    raw[start + offset] ^= 1
    path.write_bytes(raw)
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        inspect_archive(path, direction)


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_accept_seekable_zip64_local_header(tmp_path, direction, compression):
    import io
    path = package(tmp_path, direction)
    buf = io.BytesIO()
    with zipfile.ZipFile(path) as old, zipfile.ZipFile(buf, 'w', compression=compression) as new:
        for name in old.namelist():
            with new.open(name, 'w', force_zip64=True) as f:
                f.write(old.read(name))
    path.write_bytes(buf.getvalue())
    assert len(inspect_archive(path, direction)['files']) == 4


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize('force_zip64', [False, True])
def test_accept_descriptor_without_signature(tmp_path, direction, compression, force_zip64):
    import struct
    path = _streaming_package(tmp_path, direction, compression, force_zip64)
    raw = bytearray(path.read_bytes())
    info, _, _, data = _zip_offsets(raw, 'package/README.md')
    start = data + info.compress_size
    assert raw[start:start + 4] == b'PK\x07\x08'
    assert raw[start + (24 if force_zip64 else 16):][:4] == b'PK\x01\x02'
    del raw[start:start + 4]
    end = raw.rfind(b'PK\x05\x06')
    central, = struct.unpack_from('<I', raw, end + 16)
    struct.pack_into('<I', raw, end + 16, central - 4)
    path.write_bytes(raw)
    assert len(inspect_archive(path, direction)['files']) == 4


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('defect', ['missing_tag', 'truncated_field', 'expanded_size', 'compressed_size'])
def test_refuse_malformed_local_zip64_sizes(tmp_path, direction, defect):
    import io
    import struct
    path = package(tmp_path, direction)
    buf = io.BytesIO()
    with zipfile.ZipFile(path) as old, zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            with new.open(name, 'w', force_zip64=True) as f:
                f.write(old.read(name))
    raw = bytearray(buf.getvalue())
    _, local, _, _ = _zip_offsets(raw, 'package/README.md')
    name_len, = struct.unpack_from('<H', raw, local + 26)
    extra = local + 30 + name_len
    assert raw[extra:extra + 4] == b'\x01\x00\x10\x00'
    if defect == 'missing_tag':
        raw[extra] = 2
    elif defect == 'truncated_field':
        raw[extra + 2] = 17
    elif defect == 'expanded_size':
        raw[extra + 4] ^= 1
    else:
        raw[extra + 12] ^= 1
    path.write_bytes(raw)
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        inspect_archive(path, direction)


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('compression', [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_other_compression_is_not_qualified(tmp_path, direction, compression):
    info = zipfile.ZipInfo('package/extra.bin')
    info.compress_type = compression
    path = package(tmp_path, direction, extra=[(info, b'unsupported method for this audit')])
    with pytest.raises(ValueError, match='Unsupported compression'):
        inspect_archive(path, direction)


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
def test_deflate_crosses_input_and_output_boundaries(tmp_path, direction):
    import random
    data = random.Random(735).randbytes(2 * 1024**2 + 19)
    path = package(tmp_path, direction, extra=[('package/random.bin', data)])
    with zipfile.ZipFile(path) as z:
        assert z.getinfo('package/random.bin').compress_size > 2 * audit.BLOCK
    row = next(r for r in inspect_archive(path, direction)['files'] if r['path'] == 'random.bin')
    assert row['bytes'] == len(data)
    assert row['sha256'] == hashlib.sha256(data).hexdigest()
