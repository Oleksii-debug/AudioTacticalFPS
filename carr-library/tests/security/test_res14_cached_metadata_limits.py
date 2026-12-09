"""Local cache admission only: TUF signature verification is a separate gate."""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.security._files import TrustError
from carr_library.security.updates import _metadata_cache, _release, relative_path


@pytest.mark.parametrize('name,limit', [('root.json',512000), ('timestamp.json',16384),
                                        ('snapshot.json',2000000), ('targets.json',5000000),
                                        ('root_history/1.root.json',512000)])
@pytest.mark.parametrize('excess', [0,1])
def test_cache_role_limits(tmp_path, name, limit, excess):
    root = tmp_path / 'метадані'
    (root / 'root_history').mkdir(parents=True)
    target = root / name
    with target.open('wb') as stream:
        stream.truncate(limit + excess)
    before = target.stat()
    if excess:
        with pytest.raises(TrustError):
            _metadata_cache(root)
    else:
        _metadata_cache(root)
    assert target.stat().st_size == before.st_size
    assert target.stat().st_mtime_ns == before.st_mtime_ns


@pytest.mark.parametrize('kind', ['hardlink','symlink'])
@pytest.mark.parametrize('excess', [0,1])
def test_legacy_root_alias_limits(tmp_path, kind, excess):
    history = tmp_path / 'root_history'
    history.mkdir()
    version = history / '1.root.json'
    with version.open('wb') as stream:
        stream.truncate(512000 + excess)
    alias = tmp_path / 'root.json'
    try:
        if kind == 'hardlink':
            os.link(version, alias)
        else:
            alias.symlink_to(Path('root_history') / version.name)
    except OSError as exc:
        pytest.skip(str(exc))
    if excess:
        with pytest.raises(TrustError):
            _metadata_cache(tmp_path)
    else:
        _metadata_cache(tmp_path)
    assert alias.samefile(version)


@pytest.mark.parametrize('bad', ['\ud800','\udfff'])
def test_unencodable_target_path(bad):
    with pytest.raises(TrustError):
        relative_path('оновлення/' + bad + '.zip')


def release_info(notes):
    return SimpleNamespace(custom={'schema':1,'kind':'carr-application','product':'carr',
                           'channel':'stable','version':'1.1','build':2,'source_commit':'a'*40,
                           'data_schema':1,'notes':notes}, path='оновлення/пакет.zip',
                           hashes={'sha256':'b'*64},length=100)


POLICY = SimpleNamespace(product='carr',channel='stable',current_build=1,data_schema=1,max_package_bytes=100)


@pytest.mark.parametrize('bad', ['\ud800','\udfff','\x7f','\x85','\x9b','\x00'])
def test_release_rejects_bad_notes(bad):
    with pytest.raises(TrustError):
        _release(release_info('Оновлення' + bad), POLICY)


@pytest.mark.parametrize('notes', ['Оновлення\n\tВерсія 2','مرحبا بالعالم','日本語 😀',''])
def test_release_preserves_unicode(notes):
    result = _release(release_info(notes), POLICY)
    assert result.notes == notes
    assert result.target == 'оновлення/пакет.zip'


@pytest.mark.parametrize('key,value', [('build',1),('data_schema',2),('product','other'),
                                       ('source_commit','a'*39),('channel','beta')])
def test_metadata_contract_negative(key,value):
    info = release_info('Оновлення')
    info.custom[key] = value
    with pytest.raises(TrustError):
        _release(info, POLICY)
