"""Synthetic portable snapshot manifest and bounded-file admission regressions."""
from hashlib import sha256
from types import SimpleNamespace
import os
import pytest
from carr_library.sync import vault as module


def instance(tmp_path):
    owner = module.Vault.__new__(module.Vault)
    owner.root = tmp_path
    owner.max_files = 10000
    owner.max_total_bytes = 1024**3
    owner.max_manifest_bytes = 64 * 1024**2
    return owner


def manifest(dirs=(), files=()):
    return dict(version=1, kind='carr-portable-snapshot', parent=None,
                created_at='2026-11-30T00:00:00.000000Z', label='Перевірка',
                chunk_bytes=1024, directories=sorted(dirs), files=sorted(files, key=lambda x:x['path']),
                total_bytes=sum(row['size'] for row in files))


def row(path, size=0):
    return dict(path=path, size=size, sha256='a'*64, chunks=['b'*64]*((size+1023)//1024))


@pytest.mark.parametrize('size,limit', [(0,64*1024**2),(1,64*1024**2),(4096,64*1024**2),(4096,4096)])
def test_read_uses_actual_admitted_size(tmp_path, monkeypatch, size, limit):
    path=tmp_path/'receipt.json'
    data=b'x'*size
    path.write_bytes(data)
    real=module.os.fdopen
    reads=[]
    class Reader:
        def __init__(self, stream): self.stream=stream
        def __enter__(self): return self
        def __exit__(self, *args): self.stream.close()
        def fileno(self): return self.stream.fileno()
        def read(self,n):
            reads.append(n)
            return self.stream.read(n)
    monkeypatch.setattr(module.os, 'fdopen', lambda *a,**k: Reader(real(*a,**k)))
    assert module._read(path,limit)==data
    assert reads==[size+1]


def test_oversize_file_rejected(tmp_path):
    path=tmp_path/'receipt.json'; path.write_bytes(b'1234')
    with pytest.raises(module.VaultError,match='budget'):
        module._read(path,3)


@pytest.mark.parametrize('dirs,files', [([],['a']),(['a'],['a/b']),(['a','a/b'],['a/b/c']),(['а','а/é'],['а/é/дані']),(['empty'],[])])
def test_valid_tree(tmp_path,dirs,files):
    m=manifest(dirs,[row(p) for p in files]); assert instance(tmp_path)._validate_manifest(m)==m


@pytest.mark.parametrize('dirs,files', [(['a/b'],[]),(['a/b'],['a/b/c']),(['a'],['a/b/c']),(['a/b/c','a/b'],['a/b/c/d']),(['a'],['A/b']),(['é'],['e\u0301/b'])])
def test_missing_or_differently_spelled_parent(tmp_path,dirs,files):
    with pytest.raises(module.VaultError,match='parent directory'):
        instance(tmp_path)._validate_manifest(manifest(dirs,[row(p) for p in files]))


@pytest.mark.parametrize('cancel_at',[1,2,5,12,25,40])
def test_cooperative_manifest_validation(tmp_path,cancel_at):
    m=manifest(['a','a/b'],[row(f'a/b/{i:02}',3072) for i in range(10)])
    calls=[]
    def stop():
        calls.append(1)
        if len(calls)==cancel_at: raise InterruptedError('Stop')
    with pytest.raises(InterruptedError,match='Stop'):
        instance(tmp_path)._validate_manifest(m,check=stop)
    assert len(calls)==cancel_at


def store(tmp_path, m):
    raw=module._canonical(m); digest=sha256(raw).hexdigest()
    folder=tmp_path/'snapshots'; folder.mkdir()
    (folder/(digest+'.json')).write_bytes(raw)
    (tmp_path/'head.json').write_bytes(module._canonical(dict(version=1,snapshot=digest)))
    return digest


@pytest.mark.parametrize('entry',['manifest','head'])
def test_authenticated_manifest_stop_propagates(tmp_path,entry):
    m=manifest(['a'],[row(f'a/{i}',2048) for i in range(10)])
    token=store(tmp_path,m); owner=instance(tmp_path)
    calls=[]
    def stop():
        calls.append(1)
        if len(calls)==8: raise InterruptedError('Stop')
    with pytest.raises(InterruptedError,match='Stop'):
        if entry=='head': owner._head(check=stop)
        else: owner._manifest(token,token,check=stop)
    assert len(calls)==8
    assert owner._manifest(token,token)==m and owner._head()==token


def test_head_empty_observes_stop(tmp_path):
    def stop(): raise InterruptedError('Stop')
    with pytest.raises(InterruptedError,match='Stop'):
        instance(tmp_path)._head(check=stop)


def test_hash_mismatch_remains_fail_closed(tmp_path):
    m=manifest(); token=store(tmp_path,m)
    (tmp_path/'snapshots'/(token+'.json')).write_bytes(b'{}')
    with pytest.raises(module.VaultError,match='independent-token'):
        instance(tmp_path)._manifest(token,token)


def test_only_direct_parent_needed_for_complete_tree(tmp_path, monkeypatch):
    # The complete inventory guarantees transitive closure when each direct parent exists.
    real=module.PurePosixPath
    parents_access=[]
    class PathProbe:
        def __init__(self,path): self.path=real(path)
        @property
        def parents(self):
            parents_access.append(self.path)
            return self.path.parents
        @property
        def parent(self): return self.path.parent
        def __getattr__(self,name): return getattr(self.path,name)
        def __str__(self): return str(self.path)
    monkeypatch.setattr(module,'PurePosixPath',PathProbe)
    dirs=['/'.join(['a']*i) for i in range(1,101)]
    m=manifest(dirs,[row(dirs[-1]+'/x')])
    assert instance(tmp_path)._validate_manifest(m)==m
    assert not parents_access
