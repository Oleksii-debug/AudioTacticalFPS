from pathlib import Path
from hashlib import sha1,sha256
import json,sys,shutil,wave,math,struct
from carr_library.application import LibraryApp
from carr_library.ui.audio_studio import StudioController
from carr_library.audio.playlist import PlaylistStore
from carr_library.audio.playback_processing import PlaybackControls
from carr_library.library_backup import restore_backup
base=Path(__file__).parent
old=base/'historical-library'; assert not old.exists()
app=LibraryApp(old); app.create_workspace('Old playback collection')
studio=StudioController(private_root=app.root); studio.new('First chapter. Second chapter.', title='Old playback project'); studio.save_in_library()
for i in [1,2]:
 p=base/f'input-{i}.wav'
 with wave.open(str(p),'wb') as f:
  f.setparams((1,2,8000,8000*i,'NONE','PCM'))
  f.writeframes(b''.join(struct.pack('<h',round(4000*math.sin(2*math.pi*(311+i*41)*j/8000))) for j in range(8000*i)))
store=PlaylistStore(app.root,studio.project_id)
r=store.append([base/'input-1.wav',base/'input-2.wav'], labels=['Стара глава','Другий розділ'])
r=store.checkpoint(r,index=1,frame=6000,accuracy='historical_cursor',controls=PlaybackControls(speed=1.25,volume=.7,pan=-.2))
r=store.add_bookmark(r,label='Закладка оригіналу',index=1,frame=6000)
paths=store.paths(r)
archive=base/'old-backup'; digest=app.backup(archive)
receipt={'project_id':studio.project_id,'state':r.state.payload(),'queue_digest':r.digest,'manifest_sha256':digest,'recording_hashes':[sha256(p.read_bytes()).hexdigest() for p in paths], 'document_hash':sha256(store.document.read_bytes()).hexdigest(),'archive_hashes':{str(p.relative_to(archive)):sha256(p.read_bytes()).hexdigest() for p in archive.rglob('*') if p.is_file()}}
# Old library removed; all six roots must be reconstructed from the old backup.
shutil.rmtree(old)
for arm in ['base','fixed']:
 for case in ['stop-revalidate','read-revalidate','stop-close']:
  path=base/f'{arm}-{case}'
  restore_backup(archive,path,digest)
  assert (path/'library.sqlite').exists()
assert receipt['archive_hashes']=={str(p.relative_to(archive)):sha256(p.read_bytes()).hexdigest() for p in archive.rglob('*') if p.is_file()}
files={}
for name,m in list(sys.modules.items()):
 if name.startswith('carr_library') and getattr(m,'__file__',None):
  p=Path(m.__file__)
  if p.suffix=='.py':
   b=p.read_bytes();files['carr_library/'+str(p).split('/carr_library/',1)[1]]=sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
(base/'writer-loaded.json').write_text(json.dumps(files,sort_keys=True,indent=2))
(base/'old-receipt.json').write_text(json.dumps(receipt,sort_keys=True,indent=2,ensure_ascii=False))
print('historical archive', len(receipt['archive_hashes']), 'files', 'six restored libraries,',len(files),'modules',digest,r.digest)
