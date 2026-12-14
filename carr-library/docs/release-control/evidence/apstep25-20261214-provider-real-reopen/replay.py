from pathlib import Path
from hashlib import sha256, sha1
from threading import Event
from contextlib import contextmanager
import json, sys, os, shutil, tempfile
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_history import result_names, validate_history
from carr_library.provider_jobs import ProviderJobs, ProviderStep, publish_artifact
from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderError, ProviderGateway, ProviderProfile, ProviderRequest
from carr_library.security._files import json_bytes
from carr_library import provider_job_backup as component

WORK=Path('/tmp/resonance-ap25')
OLD=WORK/'old'
class Vault:
    def __init__(self): self.values={}
    def put(self,reference,binding,secret): self.values[reference,binding]=secret
    def get(self,reference,binding): return self.values[reference,binding]
    def delete(self,reference,binding): self.values.pop((reference,binding),None)
class Transport:
    def __init__(self): self.calls=[]
    def post(self,profile,route,body,headers,**options):
        self.calls.append((profile.id,route))
        return json_bytes({'choices':[{'finish_reason':'stop','message':{'role':'assistant','content':'Retained local result. Український результат.'}}], 'usage':{'prompt_tokens':3,'completion_tokens':4,'total_tokens':7}})
def bytes_map(root):
    return {p.relative_to(root).as_posix():p.read_bytes() for p in component.state_paths(root)}
def hashes(root):
    return {p.relative_to(root).as_posix():sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob('*')) if p.is_file()}
def manifest():
    package=Path(component.__file__).parent
    result={}
    for mod in list(sys.modules.values()):
        try: p=Path(mod.__file__).resolve(); rel=p.relative_to(package).as_posix()
        except (AttributeError,TypeError,ValueError): continue
        if p.suffix=='.py':
            raw=p.read_bytes(); result[rel]=sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    return dict(sorted(result.items()))
def prepare():
    if OLD.exists(): raise RuntimeError('fixture already created; reuse it')
    OLD.mkdir(); root=OLD/'library'; root.mkdir()
    app=LibraryApp(root); workspace=app.create_workspace('Owned provider backup library'); app.add_text(workspace,'Immutable original','Exact source. Український оригінал.')
    vault=Vault(); transport=Transport(); store=ProfileStore(root/'api-connections.json',vault)
    local=store.save(ProviderProfile('local','Owned local model','openai-compatible','http://127.0.0.1:8123/v1','synthetic-local',('llm',),local=True))
    ledger=BudgetLedger(root/'api-operations.sqlite'); gateway=ProviderGateway(ledger,vault=vault,transport=transport); jobs=ProviderJobs(root,store=store,gateway=gateway)
    step=ProviderStep(local,ProviderRequest('llm','Exact selected task'),OLD/'result.txt',0)
    review=jobs.review((step,),mode='LOCAL_ONLY'); job=jobs.submit(review,approved=True)
    out=jobs.run(job,approved=True,expected_plan_sha256=review.fingerprint)
    assert out['status']=='complete' and len(transport.calls)==1
    backup=OLD/'backup'; checksum=create_backup(app,backup); verify_backup(backup,checksum)
    data=bytes_map(root); restored=restore_backup(backup,OLD/'first-restored',checksum); assert bytes_map(restored)==data
    assert not (restored/'api-operations.sqlite').exists()
    assert LibraryApp(restored).search(workspace,'Exact')[0].quote==app.search(workspace,'Exact')[0].quote
    metadata={'job':job,'workspace':workspace,'manifest_sha256':checksum,'result_name':result_names(job+'_0')[1],'provider_hashes':{k:sha256(v).hexdigest() for k,v in data.items()},'archive_hashes':hashes(backup),'provider_calls':len(transport.calls),'modules':manifest()}
    (OLD/'fixture.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)); print(json.dumps({k:v for k,v in metadata.items() if k not in ('archive_hashes','modules')},ensure_ascii=False));print('modules',len(metadata['modules']))

def check_replay(label):
    meta=json.loads((OLD/'fixture.json').read_text()); backup=OLD/'backup'; before=hashes(backup); assert before==meta['archive_hashes']
    cases=[]
    def record(name,expected,fn):
        try: fn(); observed='SUCCESS'
        except InterruptedError as e: observed='STOP'; msg=str(e)
        except Exception as e: observed=type(e).__name__; msg=str(e)
        row=dict(name=name,expected=expected,observed=observed,passed=observed==expected)
        if observed!='SUCCESS': row['message']=msg
        cases.append(row); print(json.dumps(row,ensure_ascii=False),flush=True)
    with tempfile.TemporaryDirectory(prefix='actual-replay-',dir=WORK) as tmp:
        work=Path(tmp); root=restore_backup(backup,work/'restored',meta['manifest_sha256']); before_provider=bytes_map(root); target=root/component.DIRECTORY/meta['result_name']; expected=(sha256(target.read_bytes()).hexdigest(),target.stat().st_size)
        assert {k:sha256(v).hexdigest() for k,v in before_provider.items()}==meta['provider_hashes']
        assert not (root/'api-operations.sqlite').exists(); assert not (root/'api-connections.json').exists()
        stop=Event(); real_reader=component.snapshot_reader; real_info=component.file_info
        class ObservedReader:
            def __init__(self,stream,boundary):self.stream=stream;self.boundary=boundary
            def read(self,size):
                b=self.stream.read(size)
                if self.boundary=='eof' and not b:stop.set()
                return b
        @contextmanager
        def observe(boundary):
            @contextmanager
            def reader(path,info):
                selected=Path(path).name==meta['result_name']
                with real_reader(path,info) as stream:yield ObservedReader(stream,boundary) if selected else stream
                if selected and boundary=='close':stop.set()
            component.snapshot_reader=reader
            try:yield
            finally:component.snapshot_reader=real_reader
        def run_with_stop(boundary,fn):
            stop.clear()
            with observe(boundary):
                try:return fn(stop.is_set)
                finally:assert stop.is_set(), 'fault injection not reached'
        def retry():
            assert component._digest_file(target,cancelled=lambda:False)==expected
            component.validate_state_tree(None,root); assert bytes_map(root)==before_provider; assert hashes(backup)==before
        record('already stopped absent inventory','STOP',lambda:component.state_paths(work/'absent',cancelled=lambda:True))
        # A separate real retained derivative, only one entry, for final metadata.
        folder=work/'inventory'/component.DIRECTORY; folder.mkdir(parents=True); item=folder/meta['result_name']; item.write_bytes(target.read_bytes())
        def final_inventory():
            stop.clear()
            def observed(p):
                info=real_info(p); assert p==item; stop.set();return info
            component.file_info=observed
            try:component.state_paths(work/'inventory',cancelled=stop.is_set)
            finally:component.file_info=real_info
            assert stop.is_set()
        record('final inventory metadata','STOP',final_inventory); assert component.state_paths(work/'inventory')==(item,); assert item.read_bytes()==target.read_bytes()
        for boundary in ('eof','close'):
            record('retained digest '+boundary,'STOP',lambda b=boundary:run_with_stop(b,lambda c:component._digest_file(target,cancelled=c)));retry()
            record('typed restored graph '+boundary,'STOP',lambda b=boundary:run_with_stop(b,lambda c:component.validate_state_tree(None,root,cancelled=c)));retry()
            # Ordinary consumer: verify old backup, restore old backup and retry SAME target.
            record('ordinary verify '+boundary,'STOP',lambda b=boundary:run_with_stop(b,lambda c:verify_backup(backup,meta['manifest_sha256'],cancelled=c)))
            destination=work/('cancelled-'+boundary)
            record('ordinary restore '+boundary,'STOP',lambda b=boundary:run_with_stop(b,lambda c:restore_backup(backup,destination,meta['manifest_sha256'],cancelled=c)))
            assert not destination.exists(), 'cancelled restore published root'
            assert restore_backup(backup,destination,meta['manifest_sha256'])==destination
            assert bytes_map(destination)==before_provider and not (destination/'api-operations.sqlite').exists()
            assert LibraryApp(destination).search(meta['workspace'],'Exact')[0].quote
            retry()
        def normal():
            retry(); check=verify_backup(backup,meta['manifest_sha256']); assert check
            reopened=LibraryApp(root); new=work/'rebackup'; sha=create_backup(reopened,new); verify_backup(new,sha)
            nextroot=restore_backup(new,work/'reopened-again',sha); assert bytes_map(nextroot)==before_provider
            assert not (nextroot/'api-operations.sqlite').exists()
            service=ProviderJobs(nextroot); rows=service.history.records(); assert len(rows)==1 and rows[0]['state']=='complete' and not rows[0]['original_ledger']
            assert service.history.artifact(meta['job']+'_0')==target.read_bytes()
        record('ordinary verify restore rebackup reopened result','SUCCESS',normal)
        assert bytes_map(root)==before_provider and hashes(backup)==before
    result={'label':label,'python':sys.version,'fixture_manifest_sha256':meta['manifest_sha256'],'fixture_result_sha256':meta['provider_hashes'][component.DIRECTORY+'/'+meta['result_name']],'cases':cases,'passed':sum(c['passed'] for c in cases),'failed':sum(not c['passed'] for c in cases),'loaded_modules':manifest(),'archive_unchanged':hashes(backup)==before}
    (WORK/(label+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print('RESULT',result['passed'],result['failed'],'modules',len(result['loaded_modules']))

if sys.argv[1]=='prepare':prepare()
else:check_replay(sys.argv[1])
