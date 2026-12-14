from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import struct
import wave
import pytest
from carr_library.application import LibraryApp
from carr_library.audio.managed import ManagedProjects
from carr_library.ui.audio_studio import StudioController
from carr_library.library_backup import create_backup,restore_backup,verify_backup

def perform(studio, request):
    editor=studio.clip_editor(studio.clip_snapshot())
    result=studio.prepare_clip_edit(editor, request, cancelled=lambda:False)
    studio.accept_clip_edit(result)
    return result

def hashes(root):
    return {str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}

@pytest.mark.parametrize('variant',['rights','provenance','unchanged','independent-id'])
def test_exact_old_favorite_reopen_restore(tmp_path,variant):
    app=LibraryApp(tmp_path/'library');app.create_workspace('Music and effects')
    source=tmp_path/'original.wav'
    with wave.open(str(source),'wb') as stream:
        stream.setparams((1,2,8000,8000,'NONE','not compressed'));stream.writeframes(struct.pack('<h',1000)*8000)
    original=source.read_bytes();digest=sha256(original).hexdigest()
    owner=StudioController(private_root=app.root);owner.new('# First\n[duration 1]\n# Second\n[duration 1]\n',title='Музика & ефекти',input_kind='script');owner.save_in_library()
    result=perform(owner,{'action':'add','scene_id':'scene-000001','source':source,'values':{'start':.1,'duration':.5,'trim_start':.2,'gain_db':-12,'pan':-.5,'fade_in':.05,'fade_out':.05,'track':'music','title':'Theme'}})
    recipe=tmp_path/'synthetic.music.json';recipe.write_bytes((json.dumps({'schema_version':1,'engine':'procedural','sha256':digest,'rights':'Synthetic original test PCM','seed':9,'description':'Synthetic receipt fixture'},ensure_ascii=False,indent=2)+'\r\n').encode())
    first=deepcopy(perform(owner,{'action':'favorite','scene_id':'scene-000001','clip_id':result['clip_id'],'fields':{'name':'Мотив & 1','rights':'Original fixture; test use only','provenance':'Synthetic PCM by the test author','recipe_path':str(recipe)}})['asset_favorites'][0]);owner.save()
    def select_owner(root):
        selected,=(row for row in ManagedProjects(root).audio_favorites() if row.project_id==owner.project_id)
        return selected
    receiver=StudioController(private_root=app.root);receiver.new('[duration 5]\n',title='Repeated favorite reuse',input_kind='script');receiver.save_in_library()
    perform(receiver,{'action':'add_favorite','scene_id':'scene-000001','position':.1,'selected':select_owner(app.root)});receiver.save()
    path=receiver.project_path;receiver=StudioController(private_root=app.root).open(path)
    assert receiver.asset_favorites==[first]
    if variant in ('rights','provenance'):
        owner.asset_favorites[0][variant]='Revised '+variant+' — Україна';owner.save()
    elif variant=='independent-id':
        owner.asset_favorites[0]['id']='b'*32 if first['id']!='b'*32 else 'c'*32;owner.save()
    selected=select_owner(app.root);second=deepcopy(selected.value);owner_bytes=owner.project_path.read_bytes()
    expected_count=1 if variant=='unchanged' else 2;retained=None
    for pos in (1,2,3):
        perform(receiver,{'action':'add_favorite','scene_id':'scene-000001','position':pos,'selected':selected});receiver.save();receiver=StudioController(private_root=app.root).open(path)
        assert not receiver.dirty;assert len(receiver.asset_favorites)==expected_count;assert receiver.asset_favorites[0]==first
        if retained is None:retained=deepcopy(receiver.asset_favorites)
        assert receiver.asset_favorites==retained
        if expected_count==2:
            added=retained[1];assert added['id']!=first['id'];assert {k:v for k,v in added.items() if k!='id'}=={k:v for k,v in second.items() if k!='id'}
            if variant=='independent-id':assert added['id']==second['id']
    clips=receiver.plan().scenes[0].clips;assert len(clips)==4 and len({c.id for c in clips})==4
    assert [c.start for c in clips]==[.1,1,2,3];assert all(c.pan==-.5 and c.gain_db==-12 and c.trim_start==.2 for c in clips)
    target=receiver.output_dir/'assets'/clips[0].asset;origin=owner.output_dir/'assets'/first['clip']['asset'];assert target.read_bytes()==origin.read_bytes()==source.read_bytes()==original;assert target.stat().st_nlink==origin.stat().st_nlink==1;assert target.stat().st_ino!=origin.stat().st_ino;assert owner.project_path.read_bytes()==owner_bytes
    archive=tmp_path/'backup';receipt=create_backup(app,archive);verify_backup(archive,receipt);before=hashes(archive)
    root=tmp_path/'restored';restore_backup(archive,root,receipt)
    recpath=ManagedProjects(root).paths(receiver.project_id)[1];reopened=StudioController(private_root=root).open(recpath)
    assert reopened.asset_favorites==retained;perform(reopened,{'action':'add_favorite','scene_id':'scene-000001','position':4,'selected':select_owner(root)});reopened.save()
    reopened=StudioController(private_root=root).open(recpath);assert reopened.asset_favorites==retained
    clips=reopened.plan().scenes[0].clips;assert len(clips)==5 and len({c.id for c in clips})==5;assert [c.start for c in clips]==[.1,1,2,3,4];assert (reopened.output_dir/'assets'/clips[-1].asset).read_bytes()==original
    assert hashes(archive)==before and source.read_bytes()==original and owner.project_path.read_bytes()==owner_bytes
