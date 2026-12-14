"""Exercise the actual media dialog handler/backend on a restored synthetic snapshot.
Only controlled native widget/dispatcher boundaries, not a physical wx/NVDA test.
Args: historical APSTEP18 case directory, new output directory, en/uk, stop/worker, lookup/remove.
"""
import errno
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys
import wave
from unittest.mock import Mock, patch

import carr_library
from carr_library.application import LibraryApp
from carr_library.audio import media_conversion as store, media_worker as worker
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.library_backup import restore_backup, verify_backup, create_backup
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {p.relative_to(root).as_posix():digest(p) for p in sorted(root.rglob('*')) if p.is_file()}


def loaded():
    root = Path(carr_library.__file__).resolve().parent.parent
    out = {}
    for module in list(sys.modules.values()):
        file = getattr(module,'__file__',None)
        if file:
            p=Path(file).resolve()
            if p.is_file() and p.is_relative_to(root):
                k=p.relative_to(root).as_posix()
                if k.startswith(('carr_library/','bootstrap/')):
                    b=p.read_bytes()
                    out[k]=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
    return out


def main(previous_root, root, language, primary, cleanup):
    # The fixture has the same controlled methods as the repository UI tests.
    spec=importlib.util.spec_from_file_location('local_fixture',Path(__file__).with_name('local_fixture.py'))
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    root.mkdir(parents=True,exist_ok=False)
    prev=json.loads((previous_root/'setup.json').read_text())
    backup=previous_root/'snapshot'
    assert inventory(backup)==prev['archive_inventory']
    assert not any(Path(p).exists() for p in prev['original_paths'])
    with patch.object(worker,'run_process',side_effect=AssertionError('Unexpected conversion during restoration')):
        verify_backup(backup,prev['backup_receipt'])
        restored=restore_backup(backup,root/'restored',prev['backup_receipt'])
    app=LibraryApp(restored)
    broker=ResourceBroker.for_app(app.root,limits=ResourceLimits(cpu_slots=2,memory_bytes=1024**3,
        disk_bytes=256*1024**2,min_free_disk_bytes=0))
    service=MediaConversionService(app.root,ffmpeg=resolve_ffmpeg(),broker=broker)
    first=prev['job']; first_dir=service.root/first/'results/000001'
    assert inventory(first_dir)==prev['first_inventory']
    before_ids={p.name:(p.stat().st_dev,p.stat().st_ino) for p in first_dir.iterdir()}
    assert service.verify(first)==prev['first_summary']
    assert inventory(service.root/first/'inputs')==prev['input_inventory']
    assert not list((service.root/first).glob('.work-*'))
    # A different ordinary saved job is deliberately present in the same library.
    other_path=root/'Інший Ω.wav'
    with wave.open(str(other_path),'wb') as stream:
        stream.setparams((1,2,24000,0,'NONE','not compressed'))
        stream.writeframes(struct.pack('<h',4000)*2400)
    other_input=digest(other_path)
    item=service.inspect([other_path])[0]
    second=service.prepare([MediaChoice(item,item.streams[0].index,ConversionPreset())],
        title='Other Україна',allowance=ConversionAllowance(disk_bytes=32*1024**2))
    assert service.run(second)['status']=='complete'
    second_summary=service.verify(second)
    second_files=inventory(service.root/second/'results')
    # Drive ordinary refresh and load handlers, not an artificial direct _selected call.
    view,finish=fixture.view_fixture(app.root,language)
    view.frame.library=app;view.service=service;view.session=view._make_session(Mock())
    def drain():
        if view.session.busy: finish()
        assert not view.session.busy and not view.session.closed
    def select(identity):
        view.refresh();drain()
        view.jobs_list.SetSelection(next(i for i,row in enumerate(view.rows) if row['id']==identity))
        view.load();drain()
        assert view.current_job==identity
    select(first)
    view.verify();drain()
    assert view.summary==prev['first_summary'] and not view.buttons['export'].enabled
    # The missing second item actually encodes, then the original failure and cleanup failure occur.
    real_convert=worker.convert_item;real_optional=store.optional_present;real_remove=store.shutil.rmtree
    encoded=[];stages=[]
    failure=InterruptedError('Controlled resumed-item Stop') if primary=='stop' else ValueError('Controlled resumed-item verification failure')
    cleanup_error=PermissionError(errno.EACCES,'Controlled stage cleanup failure')
    def fail_after_encoding(job,definition,row,stage,ffmpeg,**kwargs):
        result=real_convert(job,definition,row,stage,ffmpeg,**kwargs)
        encoded.append(row['index']); stages.append(stage)
        raise failure
    def fail_lookup(path):
        if cleanup=='lookup' and Path(path) in stages: raise cleanup_error
        return real_optional(path)
    def fail_remove(path,*args,**kwargs):
        if cleanup=='remove' and Path(path) in stages: raise cleanup_error
        return real_remove(path,*args,**kwargs)
    with patch.object(worker,'convert_item',fail_after_encoding), patch.object(store,'optional_present',fail_lookup), patch.object(store.shutil,'rmtree',fail_remove):
        view.start();drain()
    assert encoded==[2] and len(stages)==1 and stages[0].exists()
    failed_notice=view.status.value
    expected=view._t('Stopped. Prepared inputs and completed files remain available for review.') if primary=='stop' else str(failure)
    assert failed_notice==expected,(failed_notice,expected)
    assert any('Media conversion cleanup also failed (errno=' in note for note in failure.__notes__)
    assert view.summary is None and not view.buttons['export'].enabled
    partial=service.verify(first)
    assert partial['completed']==1 and partial['status']==('cancelled' if primary=='stop' else 'failed')
    assert inventory(first_dir)==prev['first_inventory']
    failed_stage=inventory(stages[0]);assert failed_stage
    # Reentrant native list update during successful resume selects and verifies the other job.
    actual_set=view.outputs.SetItems; reentered=[]; second_notice=[]; resumed=[]
    def record_resume(job,definition,row,*args,**kwargs):
        resumed.append(row['index']);return real_convert(job,definition,row,*args,**kwargs)
    def set_items(values):
        actual_set(values)
        if values and view.current_job==first and not reentered:
            reentered.append(True)
            select(second)
            view.verify();drain()
            second_notice.append(view.status.value)
    with patch.object(worker,'convert_item',record_resume),patch.object(view.outputs,'SetItems',set_items):
        view.start();drain()
    assert resumed==[2] and reentered==[True]
    assert view.current_job==second and view.summary==second_summary
    assert len(view.outputs.items)==1 and view.buttons['export'].enabled
    assert view.status.value==second_notice[0],(view.status.value,second_notice)
    assert inventory(first_dir)==prev['first_inventory']
    assert {p.name:(p.stat().st_dev,p.stat().st_ino) for p in first_dir.iterdir()}==before_ids
    # Switch back via ordinary saved-job controls. Both prior results now exist.
    select(first);view.verify();drain()
    complete=service.verify(first)
    assert complete['completed']==2 and complete['status']=='complete'
    assert view.summary==complete and view.buttons['export'].enabled and len(view.outputs.items)==2
    trace=[]
    class Picker:
        def __init__(self,kind,value):self.kind,self.value=kind,value
        def ShowModal(self):trace.append(('show',self.kind));return 1
        def GetPath(self):return self.value
        def GetValue(self):return self.value
        def Destroy(self):trace.append(('destroy',self.kind))
    view.wx.ID_OK=1;view.wx.DD_DEFAULT_STYLE=0;view.wx.DD_DIR_MUST_EXIST=1
    view.wx.DirDialog=lambda *a,**k:Picker('parent',str(root))
    view.wx.TextEntryDialog=lambda *a,**k:Picker('name','Готовий Ω експорт')
    with patch.object(worker,'run_process',side_effect=AssertionError('Export or rebackup launched FFmpeg')):
        view.export();drain()
        target=root/'Готовий Ω експорт'
        assert trace==[('show','parent'),('destroy','parent'),('show','name'),('destroy','name')]
        assert all(digest(target/x['path'])==x['sha256'] for x in complete['outputs'])
        manifest=json.loads((target/'media-export.json').read_text(encoding='utf-8'))
        assert manifest['job']==first and len(manifest['outputs'])==2
        assert not any(p in json.dumps(manifest) for p in prev['original_paths'])
        # Whole backup after retry must also be valid and exclude the failed stage.
        new_archive=root/'final-snapshot';new_receipt=create_backup(app,new_archive);verify_backup(new_archive,new_receipt)
    assert inventory(backup)==prev['archive_inventory']
    assert inventory(stages[0])==failed_stage
    assert not any('.work-' in p.relative_to(new_archive).as_posix() for p in new_archive.rglob('*'))
    assert inventory(service.root/second/'results')==second_files and digest(other_path)==other_input
    assert broker.snapshot()['leases']==[]
    return {'status':'PASS','language':language,'primary':primary,'cleanup':cleanup,
            'failure_notice':failed_notice,'other_notice':second_notice[0],
            'resumed':resumed,'first_inventory':inventory(first_dir),
            'export_hashes':{x['path']:x['sha256'] for x in complete['outputs']},
            'backup_receipt':new_receipt,'loaded':loaded(),
            'package_origin':str(Path(carr_library.__file__).resolve()),'prefix':sys.prefix}


if __name__=='__main__':
    previous,root,lang,primary,cleanup=sys.argv[1:]
    result=main(Path(previous),Path(root),lang,primary,cleanup)
    (Path(root)/'receipt.json').write_text(json.dumps(result,sort_keys=True,ensure_ascii=False,indent=2)+'\n')
    print('PASS',lang,primary,cleanup,'loaded',len(result['loaded']))
