from email.parser import BytesParser
from hashlib import sha256
import json
from pathlib import Path
import stat
import sys
from zipfile import ZipFile, ZipInfo
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packaging"))
try:
    import audit_wheel_license_evidence as audit
finally:
    sys.path.pop(0)

PREFIX = 'example_fixture-1.0.dist-info/'

@pytest.fixture
def fixture(tmp_path):
    wheels = tmp_path / 'wheels'; wheels.mkdir()
    wheel = wheels / 'example_fixture-1.0-py3-none-any.whl'
    with ZipFile(wheel, 'w') as archive:
        archive.writestr(PREFIX+'METADATA', 'Metadata-Version: 2.4\nName: example-fixture\nVersion: 1.0\nLicense-Expression: MIT\nLicense-File: LICENSE\n\n')
        archive.writestr(PREFIX+'licenses/LICENSE', b'notice')
    lock = tmp_path / 'runtime.lock'; sbom = tmp_path / 'runtime.json'
    def repin():
        digest=sha256(wheel.read_bytes()).hexdigest()
        lock.write_text('example-fixture==1.0 --hash=sha256:'+digest+'\n')
        sbom.write_text(json.dumps(dict(bomFormat='CycloneDX',specVersion='1.5',components=[dict(name='example-fixture',version='1.0',hashes=[dict(alg='SHA-256',content=digest)])])))
    repin()
    return lock,sbom,wheels,wheel,repin

@pytest.mark.parametrize('name', ['pkg\\LICENSE',PREFIX+'licenses/nested\\LICENSE','C:/LICENSE','pkg/NOTICE:ads','pkg/\x7f/LICENSE','pkg/\x1f/LICENSE','pkg//LICENSE','pkg/../LICENSE'])
def test_unsafe_discovered_notice(fixture,name):
    *_,wheel,repin=fixture
    with ZipFile(wheel,'a') as archive: archive.writestr(name,b'bad')
    with pytest.raises(ValueError,match='unsafe license archive member'):
        audit._license_members(wheel,BytesParser().parsebytes(b'\n'))

@pytest.mark.parametrize('name',['C:/LICENSE','NOTICE:ads','nested\\LICENSE','nested/../LICENSE','/LICENSE'])
def test_unsafe_declared_notice(fixture,name):
    *_,wheel,repin=fixture
    with pytest.raises(ValueError,match='unsafe declared license path'):
        audit._license_members(wheel,BytesParser().parsebytes(('License-File: '+name+'\n\n').encode()))

@pytest.mark.parametrize('mode',[stat.S_IFLNK,stat.S_IFIFO,stat.S_IFCHR,stat.S_IFBLK,stat.S_IFSOCK])
def test_special_zip_notice(fixture,mode):
    *_,wheel,repin=fixture
    info=ZipInfo(PREFIX+'licenses/NOTICE'); info.create_system=3; info.external_attr=(mode|0o644)<<16
    with ZipFile(wheel,'a') as archive: archive.writestr(info,b'not a document')
    with pytest.raises(ValueError,match='ordinary license document'):
        audit._license_members(wheel,BytesParser().parsebytes(b'\n'))

@pytest.mark.parametrize('content',[b'',b' ',b'\n\t\r'])
def test_empty_notice_requires_review(fixture,content):
    lock,sbom,wheels,wheel,repin=fixture
    with ZipFile(wheel,'w') as archive:
        archive.writestr(PREFIX+'METADATA','Metadata-Version: 2.4\nName: example-fixture\nVersion: 1.0\nLicense-File: LICENSE\n\n')
        archive.writestr(PREFIX+'licenses/LICENSE',content)
    repin()
    row=audit.audit(lock,sbom,wheels)['components'][0]
    assert row['notice_review_required'] is True
    assert row['license_members'][0]['sha256']==sha256(content).hexdigest()

@pytest.mark.parametrize('which',['lock','sbom','wheelhouse'])
def test_inputs_changed_during_audit(fixture,monkeypatch,which):
    lock,sbom,wheels,wheel,repin=fixture
    original=audit._license_members
    def changed(*args):
        result=original(*args)
        if which=='lock': lock.write_text('# changed\n'+lock.read_text())
        elif which=='sbom': sbom.write_text(sbom.read_text()+'\n')
        else: (wheels/'extra.txt').write_text('unexpected')
        return result
    monkeypatch.setattr(audit,'_license_members',changed)
    with pytest.raises(ValueError,match='changed during the evidence audit'):
        audit.audit(lock,sbom,wheels)

def test_valid_notice_and_hashes(fixture):
    lock,sbom,wheels,wheel,repin=fixture
    result=audit.audit(lock,sbom,wheels)
    assert result['lock_sha256']==sha256(lock.read_bytes()).hexdigest()
    assert result['source_sbom_sha256']==sha256(sbom.read_bytes()).hexdigest()
    assert result['components'][0]['notice_review_required'] is False
    assert result['redistribution_clearance']=='NOT_ESTABLISHED'


def _wheel_bytes(tmp_path, *, expression='MIT', notice=b'notice', header=''):
    path = tmp_path / 'replacement.zip'
    with ZipFile(path, 'w') as archive:
        archive.writestr(PREFIX+'METADATA', 'Metadata-Version: 2.4\nName: example-fixture\nVersion: 1.0\nLicense-Expression: '+expression+'\nLicense-File: LICENSE\n'+header+'\n')
        archive.writestr(PREFIX+'licenses/LICENSE', notice)
    return path.read_bytes()


@pytest.mark.parametrize('expression,header', [('Apache-2.0',''),('GPL-3.0-only',''),('MIT','License: altered legacy\n'),('MIT','Classifier: License :: Other/Proprietary License\n')])
def test_metadata_read_is_bound_to_admitted_wheel(fixture, tmp_path, monkeypatch, expression, header):
    lock,sbom,wheels,wheel,repin=fixture
    admitted = wheel.read_bytes()
    replacement = _wheel_bytes(tmp_path,expression=expression,header=header)
    parse = audit.bundle.wheel_metadata
    def transient(path,*args,**kwargs):
        wheel.write_bytes(replacement)
        try: return parse(path,*args,**kwargs)
        finally: wheel.write_bytes(admitted)
    monkeypatch.setattr(audit.bundle,'wheel_metadata',transient)
    row = audit.audit(lock,sbom,wheels)['components'][0]
    assert row['license_expression']=='MIT'
    assert row['legacy_license'] is None
    assert row['license_classifiers']==[]
    assert row['sha256']==sha256(admitted).hexdigest()


@pytest.mark.parametrize('content',[b'changed notice',b'',b' ',b'longer synthetic document'])
def test_notice_read_is_bound_to_admitted_wheel(fixture,tmp_path,monkeypatch,content):
    lock,sbom,wheels,wheel,repin=fixture
    admitted=wheel.read_bytes()
    replacement=_wheel_bytes(tmp_path,notice=content)
    read=audit._license_members
    def transient(path,*args):
        wheel.write_bytes(replacement)
        try: return read(path,*args)
        finally: wheel.write_bytes(admitted)
    monkeypatch.setattr(audit,'_license_members',transient)
    row=audit.audit(lock,sbom,wheels)['components'][0]
    assert row['notice_review_required'] is False
    assert row['license_members'][0]['sha256']==sha256(b'notice').hexdigest()
    assert row['sha256']==sha256(admitted).hexdigest()


@pytest.mark.parametrize('mutation',['change','remove','replace-link'])
def test_earlier_wheel_is_rechecked_after_later_wheel(fixture,tmp_path,monkeypatch,mutation):
    lock,sbom,wheels,wheel,repin=fixture
    second=wheels/'second_fixture-1.0-py3-none-any.whl'
    with ZipFile(second,'w') as archive:
        archive.writestr('second_fixture-1.0.dist-info/METADATA','Metadata-Version: 2.4\nName: second-fixture\nVersion: 1.0\nLicense-File: LICENSE\n\n')
        archive.writestr('second_fixture-1.0.dist-info/licenses/LICENSE',b'other notice')
    digest=sha256(second.read_bytes()).hexdigest()
    with lock.open('a') as stream: stream.write('second-fixture==1.0 --hash=sha256:'+digest+'\n')
    bom=json.loads(sbom.read_text()); bom['components'].append(dict(name='second-fixture',version='1.0',hashes=[dict(alg='SHA-256',content=digest)])); sbom.write_text(json.dumps(bom))
    read=audit._license_members
    def mutate(path,*args):
        result=read(path,*args)
        if path.name==second.name:
            if mutation=='change': wheel.write_bytes(b'changed')
            elif mutation=='remove': wheel.unlink()
            else:
                saved=tmp_path/'saved.whl'; wheel.rename(saved); wheel.symlink_to(saved)
        return result
    monkeypatch.setattr(audit,'_license_members',mutate)
    with pytest.raises((ValueError,FileNotFoundError),match='changed during the evidence audit|expected a regular file|No such file'):
        audit.audit(lock,sbom,wheels)
