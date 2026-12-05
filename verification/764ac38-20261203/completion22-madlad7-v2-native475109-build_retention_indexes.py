from pathlib import Path
import base64, hashlib, json
from collections import defaultdict

ROOT=Path('/tmp/resonance-completion21-764ac38')

def ident(b):
    return {'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest(),'git_blob_identity_computed':hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()}

def read(name):
    return json.loads((ROOT/name).read_bytes())

def lines(name):
    return [json.loads(x) for x in (ROOT/name).read_text().splitlines() if x]

def save(name,obj):
    p=ROOT/name;p.write_bytes((json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode())
    return ident(p.read_bytes())

plan=read('archive-chunk-plan.json');created=lines('archive-created.jsonl')
assert len(plan)==len(created)==284
created=sorted(created,key=lambda x:x['part'])
assert len({x['part'] for x in created})==284
raw_parts=[];parts=[];offset=0
for p,c in zip(plan,created):
    for k,v in p.items():assert c[k]==v
    assert c['created'] is True and c['readback']=='EXACT_COMPLETE_BASE64_TEXT'
    encoded=Path(p['local_path']).read_bytes();i=ident(encoded)
    assert i['bytes']==p['bytes']<=190000 and i['sha256']==p['sha256'] and i['git_blob_identity_computed']==p['git_blob']
    raw=base64.b64decode(encoded,validate=True)
    assert p['offset']==offset and len(raw)==p['raw_bytes'] and hashlib.sha256(raw).hexdigest()==p['raw_sha256']
    raw_parts.append(raw);offset+=len(raw)
    parts.append({'part':p['part'],'offset':p['offset'],'raw_bytes':p['raw_bytes'],'raw_sha256':p['raw_sha256'],
        'blob':p['git_blob'],'bytes':p['bytes'],'sha256':p['sha256'],'encoding':'base64','readback':'EXACT_COMPLETE_BASE64_TEXT'})
whole=b''.join(raw_parts);assert whole==(ROOT/'native475109.zip').read_bytes()
archive={
    'schema':'resonance-lossless-original-zip-chunks/1','status':'COMPLETE_EXACT_READBACK',
    'repository':'Oleksii-debug/AudioTacticalFPS','run':47510920427,'job':145645757421,'artifact_id':15931274040,
    'actual_run_conclusion':'failure','archive':ident(whole),'whole_git_blob_created':False,
    'maximum_encoded_chunk_bytes':190000,'parts':parts,
    'reconstruction':'Fetch each Git blob as exact UTF8 ASCII bytes in increasing part order. Verify encoded bytes and SHA256, strictly base64-decode each complete part, verify raw bytes/SHA256 and contiguous offsets, concatenate decoded bytes, then verify whole bytes/SHA256/Git identity. Open this exact ZIP and apply its unchanged evidence-inventory.json to every original member.',
    'scope':'Complete original archive including every byte of all309 members and the sole37435039-byte nested kit; no projections or repaired outputs.',
}
archive_id=save('archive-chunk-index.json',archive)

text_plan=read('text-chunk-plan.json');text_created=lines('text-created.jsonl')
assert len(text_plan)==len(text_created)==85
created_by_path={x['local_path']:x for x in text_created};assert len(created_by_path)==85
group=defaultdict(list)
for p in text_plan:
    c=created_by_path[p['local_path']]
    for k,v in p.items():assert c[k]==v
    assert c['created'] is True and c['readback']=='EXACT_COMPLETE_UTF8_BYTES'
    b=Path(p['local_path']).read_bytes();b.decode('utf-8');i=ident(b)
    assert i['bytes']==p['bytes']<=190000 and i['sha256']==p['sha256'] and i['git_blob_identity_computed']==p['git_blob']
    group[p['original_path']].append(p)
whole_created={x['git_blob']:x for x in read('git-created.json')}
text_files=[]
for name,rows in sorted(group.items()):
    rows.sort(key=lambda x:x['part']);offset=0;reconstructed=[];parts=[]
    for n,p in enumerate(rows):
        assert p['part']==n and p['offset']==offset
        b=Path(p['local_path']).read_bytes();offset+=len(b);reconstructed.append(b)
        parts.append({'part':n,'offset':p['offset'],'blob':p['git_blob'],'bytes':p['bytes'],'sha256':p['sha256'],'encoding':'utf-8','readback':'EXACT_COMPLETE_UTF8_BYTES'})
    b=b''.join(reconstructed);original=(ROOT/'job.log') if name=='@terminal/job.log' else ROOT/'originals'/name
    assert b==original.read_bytes();i=ident(b)
    full_blob=i['git_blob_identity_computed'] if (i['git_blob_identity_computed'] in whole_created or name=='@terminal/job.log') else None
    text_files.append({'path':name,**i,'whole_git_blob_created':full_blob is not None,'whole_blob':full_blob,'parts':parts})
text={'schema':'resonance-lossless-original-text-chunks/1','status':'COMPLETE_EXACT_READBACK',
    'repository':'Oleksii-debug/AudioTacticalFPS','run':47510920427,'job':145645757421,
    'actual_run_conclusion':'failure','maximum_chunk_bytes':190000,'files':text_files,
    'reconstruction':'Fetch and verify each UTF8 Git blob in part order, concatenate its original UTF8 bytes without newline/BOM normalization or JSON parsing/reserialization, then verify the whole original bytes/SHA256/Git identity.',
    'preservation':'Exact raw bytes including original newlines/BOMs if present; no text is repaired or truncated.'}
text_id=save('text-chunk-index.json',text)

rows=read('original-members.json');represented=[]
for row in rows:
    r=dict(row);git=r.pop('git_blob');r['git_blob_identity_computed']=git
    if git in whole_created:
        r.update({'durable_representation':'EXACT_WHOLE_GIT_BLOB','blob':git,'readback':'EXACT_COMPLETE_UTF8_BYTES'})
    elif row['path']=='native/run/native-live-after.json':
        r.update({'durable_representation':'EXACT_UTF8_CHUNK_REASSEMBLY','whole_git_blob_created':False,'text_index_computed_blob':text_id['git_blob_identity_computed'],'part_count':45})
    else:
        assert row['path']=='delivered-kit/Resonance-MADLAD7-V2-Owner-Kit.zip'
        r.update({'durable_representation':'EXACT_MEMBER_OF_LOSSLESS_ORIGINAL_ZIP','whole_git_blob_created':False,'archive_index_computed_blob':archive_id['git_blob_identity_computed'],'archive_member_path':row['path']})
    represented.append(r)
manifest={'schema':'resonance-failed-native-original-durability-manifest/1','status':'COMPLETE_LOSSLESS_ORIGINALS',
    'actual_run_conclusion':'failure','repository':'Oleksii-debug/AudioTacticalFPS','run':47510920427,'job':145645757421,
    'artifact_id':15931274040,'original_members':309,'original_bytes':51241185,
    'archive_index':archive_id,'text_index':text_id,'members':represented,
    'important':'Computed whole Git identities are not falsely labelled as created blobs. Every raw original is available either as an exact whole blob or through the named complete lossless representation.'}
manifest_id=save('original-durability-manifest.json',manifest)
print(json.dumps({'archive_index':archive_id,'text_index':text_id,'manifest':manifest_id,'archive_parts':284,'text_parts':85,'direct_member_rows':sum('blob'in x for x in represented),'unique_direct_blobs':len(whole_created)}))
