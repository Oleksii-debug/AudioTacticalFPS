"""Read an old persisted restored queue through the new ordinary player consumer."""
from hashlib import sha1,sha256
from pathlib import Path
import json,os,shutil,sys
import pytest
from device_fixture import Device
from prior_pin_fixture import failed_pin_observation
from carr_library.audio import playback_processing as proc
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.player import WavePlayer
from carr_library.audio.playlist import PlaylistStore
from carr_library.operations import ResourceBroker
from carr_library.ui import playback_controls as ui

BASE=Path(__file__).parent
RECEIPT=json.loads((BASE/'old-receipt.json').read_text())

def sha(p): return sha256(p.read_bytes()).hexdigest()

@pytest.mark.parametrize('primary_kind,cleanup_kind',[('stop','revalidate'),('read','revalidate'),('stop','close')])
def test_old_backup_queue_pin_retry(tmp_path,monkeypatch,primary_kind,cleanup_kind):
    root=BASE/f'{os.environ["ARM"]}-{primary_kind}-{cleanup_kind}'
    store=PlaylistStore(root, RECEIPT['project_id']); reviewed=store.review()
    assert reviewed.digest==RECEIPT['queue_digest']
    assert reviewed.state.payload()==RECEIPT['state']
    assert store.bookmark_position(reviewed,reviewed.state.bookmarks[0])==(1,6000)
    paths=store.paths(reviewed); source=paths[1]
    assert [sha(p) for p in paths]==RECEIPT['recording_hashes']
    assert sha(store.document)==RECEIPT['document_hash']
    original={p:(sha(p),p.stat().st_ino) for p in (*paths,store.path,store.document)}
    player=WavePlayer(); device=Device(); player.native=device
    player.set_playlist(paths); player.play_index(1,start_seconds=.75)
    scratch=tmp_path/'scratch'; scratch.mkdir()
    budget=AudioBudget(threads=1,timeout=60,reserve_disk_bytes=0,max_output_bytes=16*1024**2)
    controls=reviewed.state.controls; ffmpeg=Path(shutil.which('ffmpeg')).resolve()
    prepare=ui.prepare_playback; pin=proc.PreparedPlayback.pin; attempted=[]; before=len(device.plays)
    def normal(*args,**kwargs): return prepare(*args,temporary_parent=scratch,**kwargs)
    def interrupted(value,*,cancelled):
        attempted.append(value)
        with failed_pin_observation(monkeypatch,primary_kind,cleanup_kind) as faults:
            stopped,primary,opened,closed=faults; attempted.append(primary)
            try: return pin(value,cancelled=lambda:(primary_kind=='stop' and stopped.is_set()) or cancelled())
            finally:
                assert stopped.is_set() and len(opened)==1 and opened==closed
                assert opened[0].stream.closed
    w=ui.PlaybackWorkspace(player,source,library_root=root,ffmpeg=ffmpeg)
    try:
        w.begin(budget)
        with monkeypatch.context() as patch:
            patch.setattr(ui,'prepare_playback',normal); patch.setattr(proc.PreparedPlayback,'pin',interrupted)
            expected=InterruptedError if primary_kind=='stop' else PermissionError
            with pytest.raises(expected) as caught: w.prepare(controls)
        if primary_kind=='read': assert caught.value is attempted[1]
        else: assert str(caught.value)=='Playback preparation cancelled.'
        if cleanup_kind=='close': assert any('Payload reader close also failed (errno=5)' in note for note in caught.value.__notes__)
        assert len(attempted)==2 and attempted[0]._reader is None and attempted[0]._temporary is None
        assert w.selection is None and len(device.plays)==before and not list(scratch.iterdir())
        assert ResourceBroker.for_app(root).snapshot()['leases']==[]
        assert w.close()==[] and player.playlist==paths and player.playlist_index==1
        assert len(device.plays)==before and player.status().state=='stopped'
        # Read the saved bytes in a fresh store and create a fresh player workspace.
        new_store=PlaylistStore(root,RECEIPT['project_id']); old=new_store.review()
        assert old.state.payload()==RECEIPT['state'] and old.digest==RECEIPT['queue_digest']
        assert new_store.bookmark_position(old,old.state.bookmarks[0])==(1,6000)
        reopened=ui.PlaybackWorkspace(player,source,library_root=root,ffmpeg=ffmpeg)
        try:
            reopened.begin(budget)
            with monkeypatch.context() as patch:
                patch.setattr(ui,'prepare_playback',normal); fresh=reopened.prepare(old.state.controls)
            assert (fresh.source_frames,fresh.audio_frames,fresh.sample_rate,wav_info(fresh.audio).channels)==(16000,12800,8000,2)
            assert fresh.source_sha256==RECEIPT['recording_hashes'][1]
            assert len(device.plays)==before
            reopened.play(.75); assert device.plays[-1]==(fresh.audio,.6,None)
            assert reopened.close()==[] and not list(scratch.iterdir())
        finally: reopened.close(restore=False)
        assert player.playlist==paths and player.playlist_index==1
        assert ResourceBroker.for_app(root).snapshot()['leases']==[]
        print('restored queue',old.digest,'bookmark',old.state.bookmarks[0].id,'explicit mapped playback .75→.6')
    finally:
        w.close(restore=False)
        if attempted: attempted[0].release(); attempted[0].close()
        assert all((sha(p),p.stat().st_ino)==v for p,v in original.items())
        archive=BASE/'old-backup'
        assert {str(p.relative_to(archive)):sha(p) for p in archive.rglob('*') if p.is_file()}==RECEIPT['archive_hashes']
        assert not list(scratch.iterdir())
        assert ResourceBroker.for_app(root).snapshot()['leases']==[]

@pytest.fixture(scope='session',autouse=True)
def loaded_manifest():
    yield
    files={}
    for name,m in list(sys.modules.items()):
        if name.startswith('carr_library') and getattr(m,'__file__',None):
            p=Path(m.__file__)
            if p.suffix=='.py':
                b=p.read_bytes();files['carr_library/'+str(p).split('/carr_library/',1)[1]]=sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
    (BASE/(os.environ['ARM']+'-loaded.json')).write_text(json.dumps(files,sort_keys=True,indent=2))
