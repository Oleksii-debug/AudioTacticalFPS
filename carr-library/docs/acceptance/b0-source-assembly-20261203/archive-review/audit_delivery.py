"""Independent read-only audit of the frozen b0 delivery and its sealed bundle."""
import hashlib,json,os,resource,stat,struct,unicodedata,zlib,zipfile
from contextlib import contextmanager
from pathlib import Path,PurePosixPath

COMMIT='b0a14fea4058672f2db1ae34dd012afae2da11de'
TREE='fbce7213a65d99369779f4a046e2edcf5efa78fd'
ROOT=Path('/tmp/resonance-final-b0a14-20261203')
BUNDLE=ROOT/'bundle'
DELIVERY=ROOT/'delivery'
EVIDENCE=Path('/workspace/scratch/fc3f3d8214b3/evidence/assembled-b0a14-independent-review-20261203')
ASSEMBLY=Path('/workspace/scratch/fc3f3d8214b3/evidence/assembled-b0a14-20261203/assembly.json')
CHUNK=1024*1024
PREFIX='Universal-Research-Library/'
os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
resource.setrlimit(resource.RLIMIT_AS,(2*1024**3,2*1024**3))

def pairs(items):
    result={}
    for key,value in items:
        assert key not in result,('duplicate JSON key',key)
        result[key]=value
    return result

def decode(raw):
    return json.loads(raw,object_pairs_hook=pairs)

def stamp(info):
    return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns,info.st_nlink)

@contextmanager
def held(path):
    before=path.lstat()
    assert stat.S_ISREG(before.st_mode) and not path.is_symlink(),str(path)
    with path.open('rb') as stream:
        assert stamp(os.fstat(stream.fileno()))==stamp(before),str(path)
        yield stream
        assert stamp(os.fstat(stream.fileno()))==stamp(before),str(path)
        assert stamp(path.lstat())==stamp(before),str(path)

def digest(path):
    with held(path) as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def name_key(name):
    assert isinstance(name,str) and name and '\\' not in name and ':' not in name and '\x00' not in name
    assert not name.startswith('/') and PurePosixPath(name).as_posix()==name
    assert all(part not in ('','.','..') and part.rstrip(' .')==part for part in name.split('/'))
    return unicodedata.normalize('NFC',name).casefold()

def frame(stream,info):
    raw=stream.read(30)
    sig,version,flags,method,tm,dt,crc,compressed,size,name_len,extra_len=struct.unpack('<4s5H3L2H',raw)
    assert sig==b'PK\x03\x04' and flags==info.flag_bits and method==info.compress_type and crc==info.CRC
    encoded=info.filename.encode('utf-8' if flags&0x800 else 'cp437')
    assert name_len==len(encoded) and stream.read(name_len)==encoded
    extra=stream.read(extra_len)
    if compressed==size==0xffffffff:
        assert extra==struct.pack('<HHQQ',1,16,info.file_size,info.compress_size)
    else:
        assert not extra and (size,compressed)==(info.file_size,info.compress_size)
    assert method in (0,8) and flags&~0x800==0
    decoder=zlib.decompressobj(-15) if method==8 else None
    remain=info.compress_size
    total=crc_actual=0
    sha=hashlib.sha256()
    while remain:
        block=stream.read(min(CHUNK,remain))
        assert block
        remain-=len(block)
        while True:
            payload=decoder.decompress(block,CHUNK) if decoder else block
            total+=len(payload)
            assert total<=info.file_size
            sha.update(payload);crc_actual=zlib.crc32(payload,crc_actual)
            if decoder is None:
                break
            assert not decoder.unused_data
            block=decoder.unconsumed_tail
            if decoder.eof:
                assert not remain and not block
                break
            if not block and len(payload)<CHUNK:
                break
    assert decoder is None or decoder.eof
    assert total==info.file_size and crc_actual&0xffffffff==info.CRC
    return sha.hexdigest(),total

def audit_archive(path,expected):
    rows=[]
    with held(path) as stream:
        whole=hashlib.file_digest(stream,'sha256').hexdigest()
        stream.seek(-22,os.SEEK_END)
        end=struct.unpack('<4s4H2LH',stream.read(22))
        sig,disk,cd_disk,disk_count,total_count,cd_size,cd_offset,comment=end
        assert sig==b'PK\x05\x06' and disk==cd_disk==comment==0 and disk_count==total_count
        assert cd_offset+cd_size+22==os.fstat(stream.fileno()).st_size
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos=archive.infolist()
            assert len(infos)==total_count==len(expected)
            names=[i.filename for i in infos]
            assert len(set(names))==len(names)
            assert all(n.startswith(PREFIX) for n in names)
            relative=[n[len(PREFIX):] for n in names]
            assert len({name_key(n) for n in relative})==len(relative)
            assert set(relative)==set(expected)
            position=central_bytes=0
            for info in sorted(infos,key=lambda i:i.header_offset):
                assert info.header_offset==position and not info.is_dir()
                assert info.orig_filename==info.filename and not(info.extra or info.comment or info.volume or info.reserved)
                assert stat.S_IFMT(info.external_attr>>16)==stat.S_IFREG
                stream.seek(position)
                sha,size=frame(stream,info)
                position=stream.tell()
                relative_name=info.filename[len(PREFIX):]
                assert sha==expected[relative_name],relative_name
                rows.append({'name':relative_name,'bytes':size,'sha256':sha,'crc32':format(info.CRC,'08x')})
                central_bytes+=46+len(info.filename.encode('utf-8' if info.flag_bits&0x800 else 'cp437'))
            assert position==cd_offset and central_bytes==cd_size
    return {'name':path.name,'bytes':path.stat().st_size,'sha256':whole,'entries':len(rows),'payload_bytes':sum(r['bytes'] for r in rows),'inventory':rows,'input_stable_during_read':True,'zip_headers_and_compressed_frames_exact':True}

def main():
    assembly=decode(ASSEMBLY.read_bytes())
    assert assembly['status']=='ASSEMBLED_VERIFIED' and assembly['source_still_clean']
    assert assembly['source_commit']==COMMIT and assembly['source_tree']==TREE
    assert len(assembly['steps'])==3 and all(s['status']=='PASS' and s['exit_code']==0 for s in assembly['steps'])
    manifest_raw=(BUNDLE/'bundle-manifest.json').read_bytes()
    manifest=decode(manifest_raw)
    assert manifest['source_commit']==COMMIT and manifest['source_tree']==TREE and manifest['schema']==1
    files=manifest['files']
    assert len(files)==4359 and len({name_key(n) for n in files})==len(files)
    manifest_sha=hashlib.sha256(manifest_raw).hexdigest()
    actual=set()
    for directory,dirs,names in os.walk(BUNDLE,followlinks=False):
        for name in dirs:
            assert not (Path(directory)/name).is_symlink()
        for name in names:
            actual.add((Path(directory)/name).relative_to(BUNDLE).as_posix())
    assert actual==set(files)|{'bundle-manifest.json'}
    for index,(name,expected) in enumerate(sorted(files.items()),1):
        assert digest(BUNDLE/name)==expected,name
        if index%1000==0:print('SEALED_BUNDLE',index,flush=True)
    assert digest(BUNDLE/'bundle-manifest.json')==manifest_sha
    delivery=decode((DELIVERY/'delivery-verification.json').read_bytes())
    assert delivery['source_commit']==COMMIT and delivery['source_tree']==TREE
    assert delivery['manifest_sha256']==manifest_sha and delivery['manifest_payload_files']==len(files)
    expected_archives={
        'application':{**{n:s for n,s in files.items() if n!='ocr-corresponding-source.tar'},'bundle-manifest.json':manifest_sha},
        'sources':{'ocr-corresponding-source.tar':files['ocr-corresponding-source.tar']}
    }
    archives={}
    expected_output={r['name']:r for r in assembly['artifacts']}
    assert {p.name for p in DELIVERY.iterdir()}==set(expected_output)
    for kind,wanted in expected_archives.items():
        path=DELIVERY/delivery['archives'][kind]['path']
        print('ARCHIVE_START',kind,flush=True)
        row=audit_archive(path,wanted)
        for key in ('bytes','sha256','entries','payload_bytes'):
            assert row[key]==delivery['archives'][kind][key],(kind,key)
        assert row['sha256']==expected_output[path.name]['sha256'] and row['bytes']==expected_output[path.name]['bytes']
        archives[kind]=row
        print('ARCHIVE_VERIFIED',kind,row['sha256'],flush=True)
    all_names=[r['name'] for a in archives.values() for r in a['inventory']]
    assert len(all_names)==len(set(all_names))==len(files)+1
    assert set(all_names)==set(files)|{'bundle-manifest.json'}
    small=[]
    for name in ('START_HERE_UK.txt','delivery-verification.json'):
        path=DELIVERY/name
        sha=digest(path)
        assert sha==expected_output[name]['sha256'] and path.stat().st_size==expected_output[name]['bytes']
        small.append({'name':name,'bytes':path.stat().st_size,'sha256':sha})
    inventory={kind:row.pop('inventory') for kind,row in archives.items()}
    inventory_raw=(json.dumps(inventory,indent=2,sort_keys=True)+'\n').encode()
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    (EVIDENCE/'delivery-entry-inventory.json').write_bytes(inventory_raw)
    report={'status':'PASS','source_commit':COMMIT,'source_tree':TREE,'mode':'Independent read-only whole sealed-bundle and archive audit; no product execution','bundle_payload_files':len(files),'manifest_bytes':len(manifest_raw),'manifest_sha256':manifest_sha,'all_sealed_file_hashes_verified':True,'bundle_has_no_extra_files':True,'archives':archives,'other_delivery_files':small,'archive_union_exact':True,'archive_overlap':0,'entry_inventory':{'file':'delivery-entry-inventory.json','bytes':len(inventory_raw),'sha256':hashlib.sha256(inventory_raw).hexdigest()},'source_assembly_steps_readback':'3 PASS / 0 FAIL','native_execution':'NOT_RUN','model_inference':'NOT_RUN','nvda':'NOT_RUN'}
    report_raw=(json.dumps(report,indent=2,sort_keys=True)+'\n').encode()
    (EVIDENCE/'archive-audit.json').write_bytes(report_raw)
    print('ARCHIVE_AUDIT_COMPLETE '+json.dumps({'status':'PASS','report':str(EVIDENCE/'archive-audit.json'),'report_sha256':hashlib.sha256(report_raw).hexdigest(),'archives':archives,'bundle_payload_files':len(files)},sort_keys=True),flush=True)

if __name__=='__main__':
    main()
