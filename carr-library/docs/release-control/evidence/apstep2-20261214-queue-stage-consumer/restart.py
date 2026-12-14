from pathlib import Path
from hashlib import sha256,sha1
import sys, json, wave, os
from carr_library.application import LibraryApp, open_existing_library
from carr_library.ui.audio_studio import StudioController
from carr_library.audio import playlist as p, jobs
mode, case, directory=sys.argv[1:]
root=Path(directory); root.mkdir(parents=True,exist_ok=True)
lib=root/'library'; state_file=root/'expected.json'
def digest(path):return sha256(path.read_bytes()).hexdigest()
def save(value):state_file.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True),encoding='utf8')
def load():return json.loads(state_file.read_text('utf8'))
def source_files():return tuple(root/n for n in ('Розділ.wav','Другий.wav'))
def assert_sources(expected):assert [digest(path) for path in source_files()]==expected['sources']
def reopen(expected):
    app=open_existing_library(lib)
    store=p.PlaylistStore(app.root,expected['project_id'])
    assert digest(Path(expected['project_path']))==expected['project_digest']
    review=store.review()
    return store,review
def assert_review(store,review,expected):
    assert review.state.payload()==expected['payload']
    assert review.digest==expected['queue_digest']
    assert [digest(path) for path in store.paths(review)]==expected['assets']
    assert_sources(expected)
def capture(store,review,expected):
    expected.update(payload=review.state.payload(),queue_digest=review.digest,assets=[digest(path) for path in store.paths(review)])
    return expected
if mode=='prepare':
    app=LibraryApp(lib); ctl=StudioController(private_root=app.root)
    ctl.new('Immutable narration — перезапуск',title='Queue restart'); project=ctl.save_in_library()
    store=p.PlaylistStore(app.root,ctl.project_id)
    for i,path in enumerate(source_files()):
        with wave.open(str(path),'wb') as w:
            w.setparams((1,2,8000,100,'NONE','PCM'));w.writeframes(bytes((21+i,0))*100)
    review=store.review()
    expected={'project_id':ctl.project_id,'project_path':str(project),'project_digest':digest(project),'sources':[digest(path) for path in source_files()]}
    if case!='create':
        review=store.checkpoint(store.append([source_files()[0]],review=review),index=0,frame=10,accuracy='driver_reported')
        review=store.add_bookmark(review,label='Закладка',index=0,frame=5)
    capture(store,review,expected)
    primary=jobs.RenderCancelled('synthetic Stop during exact staging') if case!='committed' else OSError('synthetic directory flush failure')
    secondary=OSError('synthetic secondary cleanup fault')
    real_seal=p._seal_stage;real_cleanup=p._remove_owned_stage;real_sync=p._sync_directory
    residue=[]
    def fail_seal(*args,**kwargs):
        real_seal(*args,**kwargs);raise primary
    def fail_cleanup(*args):
        if case=='committed':real_cleanup(*args)
        else:residue.append(str(args[0]))
        raise secondary
    def fail_sync(*args):raise primary
    p._remove_owned_stage=fail_cleanup
    if case=='committed':p._sync_directory=fail_sync
    else:p._seal_stage=fail_seal
    try:
        if case=='append':store.append([source_files()[1]],review=review)
        elif case=='committed':store.checkpoint(review,index=0,frame=20,accuracy='driver_reported')
        else:store.checkpoint(review)
        raise AssertionError('expected injected failure')
    except p.QueueChangeCommittedError as exc:
        assert case=='committed' and exc.__cause__ is primary and not exc.durability_confirmed
        capture(store,exc.review,expected)
    except jobs.RenderCancelled as exc:
        assert case!='committed' and exc is primary
    finally:
        p._seal_stage=real_seal;p._remove_owned_stage=real_cleanup;p._sync_directory=real_sync
    expected['residue']=residue
    assert_review(store,store.review(),expected);save(expected)
elif mode=='retry':
    expected=load();store,review=reopen(expected);assert_review(store,review,expected)
    if case=='append':
        result=store.append([source_files()[1]],review=review)
        assert len(result.state.items)==2 and result.state.frame==10 and len(result.state.bookmarks)==1
    elif case=='create':result=store.checkpoint(review);assert not result.state.items and result.digest is not None
    else:
        assert review.state.frame==20 and len(review.state.bookmarks)==1
        result=store.checkpoint(review,index=0,frame=30,accuracy='driver_reported')
    capture(store,result,expected);assert_review(store,result,expected);save(expected)
elif mode=='verify':
    expected=load();store,review=reopen(expected);assert_review(store,review,expected)
    if case=='append':assert expected['assets']==expected['sources']
    if case=='committed':assert review.state.frame==30
    if case=='create':assert review.state.items==() and store.path.exists()
    print('verified after process restart:',case,expected['queue_digest'])
else:raise AssertionError(mode)
modules={}
for mod in list(sys.modules.values()):
 path=getattr(mod,'__file__',None)
 if path and '/current-fixed/carr_library/' in str(path) and str(path).endswith('.py'):
  q=Path(path); b=q.read_bytes();modules[str(q).split('/current-fixed/',1)[1]]=sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
(root/(mode+'-modules.json')).write_text(json.dumps(modules,indent=2,sort_keys=True))
print('PASS',case,mode,'pid',os.getpid(),'modules',len(modules))
