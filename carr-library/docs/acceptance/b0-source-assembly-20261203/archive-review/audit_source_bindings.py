"""Read-only source bindings for the already fully audited frozen delivery."""
import ast,base64,configparser,csv,fnmatch,hashlib,io,json,os,re,stat,struct,subprocess,tarfile,tomllib,zipfile
from email.parser import BytesParser
from pathlib import Path
from audit_delivery import BUNDLE,COMMIT,TREE,EVIDENCE,decode,digest,held

REPO=Path('/workspace/scratch/fc3f3d8214b3/resonance-product-final')
def git(*args):
    return subprocess.check_output(['git','--no-replace-objects','-C',str(REPO),*args],timeout=30)
def gitblob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
ENTRIES={}
for row in git('ls-tree','-rz','--full-tree',COMMIT).split(b'\0'):
    if row:
        header,path=row.split(b'\t',1);mode,kind,sha=header.decode().split()
        ENTRIES[path.decode()]={'mode':mode,'kind':kind,'sha':sha}
def committed(path):
    row=ENTRIES[path];assert row['mode'] in ('100644','100755') and row['kind']=='blob'
    return git('cat-file','blob',row['sha'])
def binding(destination,source):
    raw=(BUNDLE/destination).read_bytes()
    assert gitblob(raw)==ENTRIES[source]['sha'],(destination,source)
    return {'bundle_path':destination,'source_path':source,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'source_git_blob':ENTRIES[source]['sha']}
def pattern(path,rule):
    parts,rules=path.split('/'),rule.split('/')
    return len(parts)==len(rules) and all(fnmatch.fnmatchcase(a,b) for a,b in zip(parts,rules))
def literal(source,name):
    for node in ast.parse(source).body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in node.targets):
            value=node.value
            if isinstance(value,ast.Call) and isinstance(value.func,ast.Name) and value.func.id=='frozenset':
                return frozenset(ast.literal_eval(value.args[0]))
            return ast.literal_eval(value)
    raise AssertionError(name)

def wheel_review():
    proof=decode((BUNDLE/'application-source.json').read_bytes())
    assert proof['source_commit']==COMMIT and proof['source_tree']==TREE
    matches=[p for p in (BUNDLE/'wheelhouse').glob('*.whl') if digest(p)==proof['wheel_sha256']]
    assert len(matches)==1
    wheel=matches[0]
    assert digest(BUNDLE.parent/'application'/wheel.name)==proof['wheel_sha256']
    project=tomllib.loads(committed('carr-library/pyproject.toml').decode())
    config=project['tool']['setuptools'];metadata=project['project']
    admitted={};required=set()
    for package in config['packages']:
        parents=[k for k in config['package-dir'] if k==package or package.startswith(k+'.')]
        parent=max(parents,key=len)
        source_dir=config['package-dir'][parent]
        tail=package[len(parent):].lstrip('.').replace('.','/')
        if tail:source_dir+='/'+tail
        prefix='carr-library/'+source_dir+'/'
        rules=config['package-data'].get('*',[])+config['package-data'].get(package,[])
        for name,row in ENTRIES.items():
            if not name.startswith(prefix):continue
            relative=name[len(prefix):]
            runtime='/' not in relative and relative.endswith(('.py','.sql'))
            is_data=any(pattern(relative,rule) for rule in rules)
            if not runtime and not is_data:continue
            if '__pycache__' in relative.split('/') or relative.endswith(('.pyc','.pyo')):continue
            if relative.endswith('.py') and not runtime:continue
            target=package.replace('.','/')+'/'+relative
            assert target not in admitted or admitted[target]==name
            admitted[target]=name
            if runtime or relative.endswith('.sql'):required.add(target)
    with zipfile.ZipFile(wheel) as archive:
        infos=archive.infolist()
        assert len({i.filename for i in infos})==len(infos)
        assert all(not i.is_dir() and stat.S_IFMT(i.external_attr>>16) in (0,stat.S_IFREG) for i in infos)
        files={i.filename:archive.read(i) for i in infos}
    prefix=metadata['name'].replace('-','_')+'-'+metadata['version']+'.dist-info/'
    standard={'METADATA','WHEEL','RECORD','entry_points.txt','top_level.txt'}
    licences={}
    for rule in metadata.get('license-files',[]):
        selected=[p for p in ENTRIES if p.startswith('carr-library/') and pattern(p[len('carr-library/'):],rule)]
        assert selected
        for p in selected:licences[prefix+'licenses/'+p[len('carr-library/'):]]=p
    assert set(files)==set(admitted)|set(licences)|{prefix+n for n in standard}
    rows=[]
    for name,src in sorted({**admitted,**licences}.items()):
        assert gitblob(files[name])==ENTRIES[src]['sha'],name
        rows.append({'wheel_path':name,'source_path':src,'source_git_blob':ENTRIES[src]['sha'],'sha256':hashlib.sha256(files[name]).hexdigest()})
    record_rows={}
    for row in csv.reader(io.StringIO(files[prefix+'RECORD'].decode()),strict=True):
        assert len(row)==3 and row[0] not in record_rows
        record_rows[row[0]]=row[1:]
    assert set(record_rows)==set(files)
    for name,(value,size) in record_rows.items():
        if name==prefix+'RECORD':assert (value,size)==('','');continue
        algorithm,encoded=value.split('=',1)
        assert algorithm in ('sha256','sha384','sha512')
        assert base64.urlsafe_b64encode(hashlib.new(algorithm,files[name]).digest()).decode().rstrip('=')==encoded
        assert int(size)==len(files[name])
    parsed=BytesParser().parsebytes(files[prefix+'METADATA'])
    assert parsed['Name']==metadata['name'] and parsed['Version']==metadata['version']
    parser=configparser.ConfigParser(interpolation=None);parser.optionxform=str
    parser.read_string(files[prefix+'entry_points.txt'].decode())
    expected=dict(metadata.get('entry-points',{}))
    for key,group in (('scripts','console_scripts'),('gui-scripts','gui_scripts')):
        if metadata.get(key):expected[group]=metadata[key]
    assert {s:dict(parser.items(s)) for s in parser.sections()}==expected
    assert len(admitted)==proof['payload_files']==535 and len(required)==proof['required_runtime_files']==464
    return {'path':'wheelhouse/'+wheel.name,'bytes':wheel.stat().st_size,'sha256':proof['wheel_sha256'],'source_commit':COMMIT,'source_tree':TREE,'payload_files':len(admitted),'required_runtime_files':len(required),'all_declared_package_data_and_licenses_exact':True,'record_all_entries_verified':True,'entry_points_exact':True,'bindings':rows}

def copied_review():
    mappings={}
    commands=sorted(p.name for p in BUNDLE.glob('*.cmd'))
    assert len(commands)==8
    for name in commands+['install_windows.py']:mappings[name]='packaging/'+name
    for path in BUNDLE.glob('tools/**/*.py'):
        mappings[path.relative_to(BUNDLE).as_posix()]='packaging/'+path.name
    for path in (BUNDLE/'tools').rglob('*'):
        if not path.is_file() or path.suffix=='.py':continue
        rel=path.relative_to(BUNDLE).as_posix()
        if rel.startswith('tools/audio-setup/'):src='packaging/'+rel[len('tools/audio-setup/'):]
        elif rel.startswith('tools/piper-setup/'):src='packaging/'+rel[len('tools/piper-setup/'):]
        elif rel.startswith('tools/qwen-setup/'):src='packaging/qwen-setup/'+path.name
        else:raise AssertionError(rel)
        mappings[rel]=src
    for target,src in {
        'README.txt':'RUNNING.md','START_UK.txt':'START_UK.txt','START_V3_UK.txt':'START_V3_UK.txt',
        'LOCAL_AUDIO_SETUP.txt':'LOCAL_AUDIO_SETUP.md','LOCAL_NATIVE_SETUP.txt':'LOCAL_NATIVE_SETUP.md',
        'UKRAINIAN_VOICES_SETUP.txt':'UKRAINIAN_VOICES_SETUP.txt','LOCAL_MODEL_SETUP_EN.txt':'LOCAL_MODEL_SETUP_EN.txt',
        'LOCAL_MODEL_SETUP_UK.txt':'LOCAL_MODEL_SETUP_UK.txt'}.items():
        mappings[target]='docs/'+src
    mappings['models/MODEL_LICENSE.txt']='packaging/MODEL_LICENSE.txt'
    bindings=[binding(dst,'carr-library/'+src) for dst,src in sorted(mappings.items())]
    cmd=[]
    for name in commands:
        raw=(BUNDLE/name).read_bytes()
        assert not raw.startswith((b'\xef\xbb\xbf',b'\xff\xfe',b'\xfe\xff'))
        stripped=raw.replace(b'\r\n',b'')
        assert b'\n' not in stripped and b'\r' not in stripped and raw.endswith(b'\r\n')
        cmd.append({'name':name,'bytes':len(raw),'crlf_lines':raw.count(b'\r\n'),'bare_lf':0,'bom':False})
    return {'source_copies':bindings,'helper_files':sum(r['bundle_path'].startswith('tools/') for r in bindings),'cmd_files':cmd}

def launcher_review():
    receipt=decode((BUNDLE/'native-launcher-build.json').read_bytes())
    sources=[]
    for name,sha in receipt['source_sha256'].items():
        raw=committed('carr-library/packaging/native-launcher/'+name)
        assert hashlib.sha256(raw).hexdigest()==sha
        sources.append({'name':name,'sha256':sha,'source_git_blob':gitblob(raw)})
    assert len(sources)==5
    lock=decode(committed('carr-library/packaging/native-launcher/toolchain.lock.json'))
    assert receipt['toolchain']['version']==lock['version']
    assert receipt['toolchain']['archive_sha256']==lock['x86_64-linux']['sha256']
    assert receipt['toolchain']['archive_bytes']==lock['x86_64-linux']['bytes']
    data=(BUNDLE/'ResearchLibrary.exe').read_bytes()
    assert len(data)==receipt['pe']['bytes'] and hashlib.sha256(data).hexdigest()==receipt['pe']['sha256']
    assert data[:2]==b'MZ'
    pe=struct.unpack_from('<I',data,0x3c)[0]
    assert data[pe:pe+4]==b'PE\0\0'
    machine,sections,timestamp,_,_,optional_size,_=struct.unpack_from('<HHIIIHH',data,pe+4)
    optional=pe+24
    assert machine==0x8664 and struct.unpack_from('<H',data,optional)[0]==0x20b
    subsystem,flags=struct.unpack_from('<HH',data,optional+68)
    assert subsystem==2 and flags&0x160==0x160
    assert timestamp==receipt['pe']['timestamp']
    assert struct.unpack_from('<II',data,optional+112+4*8)==(0,0)
    sections_start=optional+optional_size
    ranges=[struct.unpack_from('<IIII',data,sections_start+i*40+8) for i in range(sections)]
    def offset(rva):
        for vsize,va,rsize,rpos in ranges:
            if va<=rva<va+max(vsize,rsize):
                assert rva-va<rsize
                return rpos+rva-va
        raise AssertionError(rva)
    imports=[]
    directory,size=struct.unpack_from('<II',data,optional+112+8)
    cursor=offset(directory)
    for i in range(size//20):
        row=struct.unpack_from('<IIIII',data,cursor+i*20)
        if not any(row):break
        pos=offset(row[3]);end=data.index(b'\0',pos,pos+260)
        imports.append(data[pos:end].decode())
    assert set(imports)==set(receipt['pe']['imports'])=={'KERNEL32.dll','USER32.dll','SHELL32.dll'}
    assert committed('carr-library/packaging/native-launcher/launcher.manifest') in data
    return {'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'source_files':sources,'toolchain_lock_exact':True,'machine':'x86_64','subsystem':'windows-gui','aslr_dep_high_entropy':True,'imports':imports,'embedded_manifest_exact':True,'certificate_table_present':False,'authenticode_signed':False,'native_execution':'NOT_RUN','reuse':'Existing binary matched exact unchanged C/manifest/toolchain source hashes; no new compile claim'}

def component_review():
    sealed=decode((BUNDLE/'bundle-manifest.json').read_bytes())['files']
    model=decode((BUNDLE/'models/minilm-manifest.json').read_bytes())
    source=committed('carr-library/packaging/model_bundle.py').decode()
    assert model['repo']==literal(source,'REPO') and model['revision']==literal(source,'REVISION')
    assert set(model['hashes'])==literal(source,'FILES')
    assert {p.name for p in (BUNDLE/'models/minilm').iterdir()}==set(model['hashes'])
    for name,sha in model['hashes'].items():
        assert sealed['models/minilm/'+name]==sha
    for name,sha in literal(source,'PUBLISHED').items():
        assert model['hashes'][name]==sha
    lock=decode(committed('carr-library/packaging/windows-ocr.lock.json'))
    ocr=decode((BUNDLE/'ocr/ocr-manifest.json').read_bytes())
    assert ocr==lock['manifest']
    assert set(ocr['files'])==set(lock['output_files'])
    assert {p.relative_to(BUNDLE/'ocr').as_posix() for p in (BUNDLE/'ocr').rglob('*') if p.is_file()}==set(ocr['files'])|{'ocr-manifest.json'}
    for name,row in ocr['files'].items():
        locked=lock['output_files'][name]
        assert row['sha256']==locked['sha256']==sealed['ocr/'+name]
        assert row['size']==locked['size']==(BUNDLE/'ocr'/name).stat().st_size
        if 'text' in locked:assert (BUNDLE/'ocr'/name).read_bytes()==locked['text'].encode()
    source_lock=lock['source_archive'];tarpath=BUNDLE/source_lock['filename']
    assert source_lock['sha256']==sealed[source_lock['filename']] and source_lock['size']==tarpath.stat().st_size
    expected={r['name']:r for r in source_lock['entries']};tar_rows=[]
    with held(tarpath) as stream,tarfile.open(fileobj=stream,mode='r:') as archive:
        members=archive.getmembers()
        assert len(members)==len(expected)==37 and len({m.name for m in members})==len(members)
        assert {m.name for m in members}==set(expected)
        for member in members:
            assert member.isfile() and not member.linkname and not member.pax_headers
            row=expected[member.name]
            with archive.extractfile(member) as payload:
                sha=hashlib.file_digest(payload,'sha256').hexdigest()
            if 'text' in row:
                wanted=row['text'].encode();size=len(wanted);expected_sha=hashlib.sha256(wanted).hexdigest()
            else:
                artifact=lock['artifacts'][row['artifact']]
                size=artifact['size'];expected_sha=artifact['sha256']
            assert member.size==size and sha==expected_sha,member.name
            tar_rows.append({'name':member.name,'bytes':size,'sha256':sha})
    provenance=decode((BUNDLE/'ocr/OCR_PROVENANCE.json').read_bytes())
    return {'minilm':{'repo':model['repo'],'revision':model['revision'],'files':len(model['hashes']),'exact_committed_published_hashes':True,'all_payloads_match_sealed_inventory':True,'inference':'NOT_RUN'},'ocr':{'version':ocr['version'],'runtime_files':len(ocr['files']),'all_outputs_and_manifest_match_committed_lock':True,'language_models':[m['language'] for m in provenance['models']],'source_archive_sha256':source_lock['sha256'],'source_archive_entries':tar_rows,'original_source_packages':sum('artifact' in r for r in expected.values()),'native_execution':'NOT_RUN'}}

def main():
    assert git('rev-parse',COMMIT+'^{tree}').decode().strip()==TREE
    report={'status':'PASS','source_commit':COMMIT,'source_tree':TREE,'mode':'Independent static readback against exact committed blobs and sealed file hashes; no package execution, inference or compile','wheel':wheel_review(),'copies':copied_review(),'launcher':launcher_review(),'components':component_review(),'native_windows':'NOT_RUN','installed_windows':'NOT_RUN','nvda':'NOT_RUN'}
    raw=(json.dumps(report,indent=2,sort_keys=True)+'\n').encode()
    path=EVIDENCE/'source-binding-review.json';path.write_bytes(raw)
    print(json.dumps({'status':'PASS','path':str(path),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'wheel_payload':report['wheel']['payload_files'],'required_runtime':report['wheel']['required_runtime_files'],'source_copies':len(report['copies']['source_copies']),'helper_files':report['copies']['helper_files'],'cmd_files':len(report['copies']['cmd_files']),'minilm_files':report['components']['minilm']['files'],'ocr_files':report['components']['ocr']['runtime_files'],'ocr_source_entries':len(report['components']['ocr']['source_archive_entries'])},sort_keys=True))
if __name__=='__main__':main()
