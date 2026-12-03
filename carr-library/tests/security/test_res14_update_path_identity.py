"""Real signed ZIP admission follows the Windows installer path contract.

Generated TUF keys and temporary synthetic files only; no setup is executed.
"""
import importlib.util
import io
from pathlib import Path
import unicodedata
import zipfile

import pytest

from carr_library.security._files import TrustError
from carr_library.security.installation import unpack
from carr_library.security.updates import LocalRepositoryClient, relative_path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'res14_update_trusted_path_contract', ROOT / 'packaging/install_windows.py')
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


def signed_zip(repository, tmp_path, entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        for name, raw in entries:
            archive.writestr(name, raw)
    repository.publish(data.getvalue())
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    review = client.check(repository.root, repository.target_path)
    return client.download(repository.root, repository.target_path,
                           reviewed_sha256=review.sha256, reviewed_release=review)


INVALID_PATHS = [
    'data/' + '\U0001f600' * 120 + 'x',  # 241 UTF-16 units, 121 Python characters
    'data/' + '\U00020000' * 121,
    '/'.join(['\U00010400' * 50] * 11),  # components fit, complete path does not
    '/'.join(['x'] * 65),
    'data/line\x7f.txt',
    'data/line\x85.txt',
    'data/line\x9f.txt',
    'data/\ud800.txt',
    'data/CONIN$.txt',
    'data/LPT\u00b2.txt',
]
INVALID_IDS = ['component-241-utf16', 'component-242-utf16', 'path-over-1024-utf16',
               'depth-65', 'control-del', 'control-nel', 'control-apc',
               'surrogate', 'console-device', 'superscript-device']


@pytest.mark.parametrize('name', INVALID_PATHS, ids=INVALID_IDS)
def test_update_and_bootstrap_refuse_same_invalid_windows_paths(name):
    with pytest.raises(ValueError):
        installer._relative_path(name)
    with pytest.raises(TrustError):
        relative_path(name)


@pytest.mark.parametrize('name', [
    'data/' + '\U0001f600' * 120,
    'data/' + 'a' * 240,
    '/'.join(['a' * 200] * 5 + ['b' * 19]),  # exactly 1024 UTF-16 units
    '/'.join(['x'] * 64),
    'дані/книга.txt',
    'data/e\u0301.txt',
    'data/é.txt',
    '日本語/文書.txt',
    'العربية/كتاب.txt',
], ids=['component-240-utf16', 'component-240-ascii', 'path-1024-utf16',
        'depth-64', 'ukrainian', 'nfd', 'nfc', 'japanese', 'arabic'])
def test_update_and_bootstrap_preserve_valid_path_spelling(name):
    assert installer._relative_path(name).as_posix() == name
    assert '/'.join(relative_path(name)) == name


@pytest.mark.parametrize('name', INVALID_PATHS[:7], ids=INVALID_IDS[:7])
def test_signed_invalid_member_is_rejected_before_stage_exists(repository, tmp_path, name):
    package = signed_zip(repository, tmp_path, [(name, b'synthetic payload')])
    original = package.path.read_bytes()
    stage = tmp_path / 'stage'
    with pytest.raises(TrustError):
        unpack(package, stage, repository.policy())
    assert not stage.exists()
    assert package.path.read_bytes() == original


@pytest.mark.parametrize('text', ['é', 'ї', '가'])
@pytest.mark.parametrize('shape', ['file', 'parent', 'file-parent', 'explicit-directory'])
@pytest.mark.parametrize('reverse', [False, True])
def test_signed_canonical_aliases_are_rejected_before_staging(
        repository, tmp_path, text, shape, reverse):
    other = unicodedata.normalize('NFD', text)
    assert other != text
    if shape == 'file':
        entries = [(f'data/{text}.txt', b'first'), (f'data/{other}.txt', b'second')]
    elif shape == 'parent':
        entries = [(f'data/{text}/first.txt', b'first'), (f'data/{other}/second.txt', b'second')]
    elif shape == 'file-parent':
        entries = [(f'data/{text}', b'first'), (f'data/{other}/second.txt', b'second')]
    else:
        entries = [(f'data/{text}/', b''), (f'data/{other}/second.txt', b'second')]
    if reverse:
        entries.reverse()
    package = signed_zip(repository, tmp_path, entries)
    original = package.path.read_bytes()
    stage = tmp_path / 'stage'
    with pytest.raises(TrustError, match='alias'):
        unpack(package, stage, repository.policy())
    assert not stage.exists()
    assert package.path.read_bytes() == original


@pytest.mark.parametrize('directory', ['дані', 'é', 'e\u0301', '日本語', '\U00010400'])
def test_signed_valid_unicode_tree_roundtrips_without_rewriting(repository, tmp_path, directory):
    entries = [(directory + '/', b''),
               (directory + '/перший.txt', b'first exact bytes'),
               (directory + '/second.txt', b'second exact bytes')]
    package = signed_zip(repository, tmp_path, entries)
    stage = unpack(package, tmp_path / 'stage', repository.policy())
    assert {p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file()} == {
        name for name, _ in entries if not name.endswith('/')}
    for name, raw in entries:
        if not name.endswith('/'):
            assert (stage / name).read_bytes() == raw
