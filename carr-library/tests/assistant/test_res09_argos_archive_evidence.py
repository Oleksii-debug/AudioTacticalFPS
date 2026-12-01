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
    with pytest.raises(ValueError):
        inspect_archive(package(tmp_path, extra=[(name,b'x')]), 'en-uk')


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
