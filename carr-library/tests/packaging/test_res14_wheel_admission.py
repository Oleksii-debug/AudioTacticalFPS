"""Source-only preflight tests; no wheel is installed or executed."""
import importlib.util
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).parents[2]
spec = importlib.util.spec_from_file_location('res14_bundle', ROOT / 'packaging/build_windows_bundle.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

WHEEL = 'sample_pkg-1.0-py3-none-any.whl'
MEMBER = 'sample_pkg-1.0.dist-info/METADATA'
HEADER = b'Metadata-Version: 2.3\nName: Sample-Pkg\nVersion: 1.0\n'
PIN = b'sample-pkg==1.0 --hash=sha256:' + b'a' * 64 + b'\n'


def write_wheel(tmp_path, metadata, member=MEMBER):
    path = tmp_path / WHEEL
    with ZipFile(path, 'w') as archive:
        archive.writestr(member, metadata)
    return path


@pytest.mark.parametrize('extra', [
    b'Name: another\n', b'nAmE: Sample-Pkg\n', b'Version: 9.0\n',
    b'Metadata-Version: 2.1\n', b'Requires-Python: >=3.9\nRequires-Python: <3\n',
    b'License: MIT\nLicense: proprietary\n',
    b'License-Expression: MIT\nLicense-Expression: GPL-3.0-only\n',
    b'not a header\nRequires-Dist: hidden_dependency\n',
])
@pytest.mark.parametrize('snapshot', [False, True])
def test_ambiguous_headers_rejected(tmp_path, extra, snapshot):
    path = write_wheel(tmp_path, HEADER + extra + b'\nDescription')
    with pytest.raises(ValueError):
        builder.wheel_metadata(path, raw=path.read_bytes() if snapshot else None)


@pytest.mark.parametrize('member', [
    'another-1.0.dist-info/METADATA', 'sample_pkg-9.0.dist-info/METADATA',
    'nested/sample_pkg-1.0.dist-info/METADATA',
])
def test_dist_info_identity(tmp_path, member):
    path = write_wheel(tmp_path, HEADER + b'\n', member)
    with pytest.raises(ValueError):
        builder.wheel_metadata(path)


@pytest.mark.parametrize('metadata', [b'Version: 1.0\n\n', b'Name: \xff\nVersion: 1.0\n\n'])
def test_missing_or_invalid_name(tmp_path, metadata):
    with pytest.raises(ValueError):
        builder.wheel_metadata(write_wheel(tmp_path, metadata))


@pytest.mark.parametrize('snapshot', [False, True])
def test_valid_metadata_keeps_multiple_dependencies_and_utf8_description(tmp_path, snapshot):
    path = write_wheel(tmp_path, HEADER + b'Requires-Dist: first\nRequires-Dist: second\n\n' + 'Опис'.encode())
    name, version, metadata = builder.wheel_metadata(path, raw=path.read_bytes() if snapshot else None)
    assert name == 'sample-pkg' and str(version) == '1.0'
    assert metadata.get_all('Requires-Dist') == ['first', 'second']


@pytest.mark.parametrize('snapshot', [False, True])
def test_vendored_metadata_does_not_replace_root_identity_or_dependencies(tmp_path, snapshot):
    path = write_wheel(tmp_path, HEADER + b'Requires-Dist: root_dependency\n\n')
    with ZipFile(path, 'a') as archive:
        archive.writestr('sample_pkg/_vendor/other-9.0.dist-info/METADATA',
                         b'Name: other\nVersion: 9.0\nRequires-Dist: vendored_dependency\n\n')
        archive.writestr('sample_pkg/_vendor/sample_pkg-0.1.dist-info/METADATA',
                         b'Name: sample-pkg\nVersion: 0.1\nRequires-Dist: obsolete_dependency\n\n')
    name, version, metadata = builder.wheel_metadata(path, raw=path.read_bytes() if snapshot else None)
    assert (name, str(version)) == ('sample-pkg', '1.0')
    assert metadata.get_all('Requires-Dist') == ['root_dependency']


@pytest.mark.parametrize('snapshot', [False, True])
@pytest.mark.parametrize('conflict', [
    'another-1.0.dist-info/METADATA',
    'sample_pkg/_vendor/../../sample_pkg-1.0.dist-info/METADATA',
])
def test_vendored_metadata_does_not_hide_root_conflicts(tmp_path, snapshot, conflict):
    path = write_wheel(tmp_path, HEADER + b'\n')
    with ZipFile(path, 'a') as archive:
        archive.writestr('sample_pkg/_vendor/other-9.0.dist-info/METADATA',
                         b'Name: other\nVersion: 9.0\n\n')
        archive.writestr(conflict, HEADER + b'\n')
    with pytest.raises(ValueError, match='metadata'):
        builder.wheel_metadata(path, raw=path.read_bytes() if snapshot else None)


def test_oversized_lock_rejected(tmp_path):
    path = tmp_path / 'fixture.lock'
    path.write_bytes(PIN + b'#' + b'x' * (1024 * 1024))
    with pytest.raises(ValueError, match='byte bound'):
        builder.read_lock(path)


def test_lock_at_bound_is_accepted(tmp_path):
    path = tmp_path / 'fixture.lock'
    path.write_bytes(PIN + b'#' + b'x' * (1024 * 1024 - len(PIN) - 1))
    assert builder.read_lock(path) == {'sample-pkg': ('1.0', {'a' * 64})}


def test_valid_continued_lock_with_crlf(tmp_path):
    path = tmp_path / 'fixture.lock'
    path.write_bytes(b'sample-pkg==1.0 \\\r\n --hash=sha256:' + b'a' * 64 + b'\r\n')
    assert builder.read_lock(path) == {'sample-pkg': ('1.0', {'a' * 64})}
