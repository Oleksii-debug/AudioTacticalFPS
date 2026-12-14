"""Finite media recovery proof across independently started Python processes.
Only synthetic lawful WAVs; no provider/model/device calls.
"""
import errno
import hashlib
import json
from pathlib import Path
import struct
import sys
import threading
import wave
from unittest.mock import patch

from carr_library.application import LibraryApp
from carr_library.audio import media_conversion as store, media_worker as worker
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, MediaChoice, ConversionPreset
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob('*')) if p.is_file()}


def loaded():
    root = Path(__import__('carr_library').__file__).resolve().parent.parent
    out = {}
    for module in list(sys.modules.values()):
        file = getattr(module, '__file__', None)
        if file:
            p = Path(file).resolve()
            if p.is_relative_to(root) and p.is_file():
                b = p.read_bytes()
                out[p.relative_to(root).as_posix()] = hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
    return out


def setup(root, primary, cleanup):
    app = LibraryApp(root / 'library')
    app.create_workspace('Synthetic recovery Україна')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    originals = [root / f'Оригінал Ω {i}.wav' for i in range(2)]
    for i, p in enumerate(originals):
        with wave.open(str(p), 'wb') as w:
            w.setparams((1,2,24000,0,'NONE','not compressed'))
            w.writeframes(struct.pack('<h',1000+i*2000)*4800)
    original_hashes = [sha(p) for p in originals]
    selected = service.inspect(originals)
    choices = [MediaChoice(x,x.streams[0].index,ConversionPreset()) for x in selected]
    job = service.prepare(choices, allowance=ConversionAllowance(disk_bytes=32*1024**2))
    real_convert = worker.convert_item
    real_optional = store.optional_present
    real_rmtree = store.shutil.rmtree
    stop = threading.Event()
    primary_error = InterruptedError('Controlled second-item Stop') if primary == 'stop' else ValueError('Controlled second-item failure')
    cleanup_error = PermissionError(errno.EACCES, 'Controlled stage cleanup failure')
    failed_stages, encoded = [], []
    def convert_then_fail(job_dir, definition, row, stage, ffmpeg, **kwargs):
        result = real_convert(job_dir, definition, row, stage, ffmpeg, **kwargs)
        encoded.append(row['index'])
        if row['index'] == 2:
            failed_stages.append(stage)
            if primary == 'stop':
                stop.set()
            raise primary_error
        return result
    def fail_lookup(path):
        if Path(path) in failed_stages and cleanup == 'lookup':
            raise cleanup_error
        return real_optional(path)
    def fail_remove(path, *args, **kwargs):
        if Path(path) in failed_stages and cleanup == 'remove':
            raise cleanup_error
        return real_rmtree(path,*args,**kwargs)
    with patch.object(worker,'convert_item',convert_then_fail), patch.object(store,'optional_present',fail_lookup), patch.object(store.shutil,'rmtree',fail_remove):
        try:
            service.run(job,cancelled=stop.is_set)
        except (InterruptedError,ValueError) as error:
            assert (error.__cause__ is primary_error) if primary == 'stop' else (error is primary_error)
        else:
            raise AssertionError('Expected primary failure')
    assert encoded == [1,2] and len(failed_stages)==1
    assert failed_stages[0].is_dir()
    assert any('Media conversion cleanup also failed (errno=' in note for note in primary_error.__notes__)
    assert not broker.snapshot()['leases']
    first = service.verify(job)
    assert first['completed']==1 and first['status']==('cancelled' if primary=='stop' else 'failed')
    first_dir = service.root / job / 'results' / '000001'
    first_inventory = inventory(first_dir)
    assert len(first_inventory)==2
    retained_inputs = inventory(service.root / job / 'inputs')
    stage_inventory = inventory(failed_stages[0])
    assert stage_inventory
    archive = root / 'snapshot'
    with patch.object(worker,'run_process',side_effect=AssertionError('Backup or verify launched FFmpeg')):
        receipt = create_backup(app, archive)
        verify_backup(archive, receipt)
    assert inventory(failed_stages[0]) == stage_inventory
    assert [sha(p) for p in originals] == original_hashes
    assert not any('.work-' in p.relative_to(archive).as_posix() for p in archive.rglob('*'))
    archive_inventory = inventory(archive)
    for p in originals: p.unlink()
    return {'job':job,'backup_receipt':receipt,'archive_inventory':archive_inventory,
            'first_inventory':first_inventory,'first_summary':first,'input_inventory':retained_inputs,
            'original_hashes':original_hashes,'original_paths':[str(p) for p in originals],
            'failed_stage':str(failed_stages[0].relative_to(root)),'failed_stage_inventory':stage_inventory,
            'loaded':loaded(),'status':'PASS'}


def resume(root, previous):
    archive=root/'snapshot'
    assert inventory(archive)==previous['archive_inventory']
    assert inventory(root/previous['failed_stage'])==previous['failed_stage_inventory']
    assert not any(Path(p).exists() for p in previous['original_paths'])
    job=previous['job']
    with patch.object(worker,'run_process',side_effect=AssertionError('Restore or read-only verify launched FFmpeg')):
        verify_backup(archive,previous['backup_receipt'])
        restored=restore_backup(archive,root/'restored',previous['backup_receipt'])
        app=LibraryApp(restored)
        service=MediaConversionService(app.root,ffmpeg='/optional-runtime-removed/ffmpeg')
        assert service.verify(job)==previous['first_summary']
    assert inventory(service.root/job/'inputs')==previous['input_inventory']
    assert not list((service.root/job).glob('.work-*'))
    first_dir=service.root/job/'results'/'000001'
    assert inventory(first_dir)==previous['first_inventory']
    before_ids={p.name:(p.stat().st_dev,p.stat().st_ino) for p in first_dir.iterdir()}
    broker=ResourceBroker.for_app(app.root,limits=ResourceLimits(cpu_slots=2,memory_bytes=1024**3,disk_bytes=256*1024**2,min_free_disk_bytes=0))
    service=MediaConversionService(app.root,ffmpeg=resolve_ffmpeg(),broker=broker)
    actual=worker.convert_item
    encoded=[]
    def observed(job_dir,definition,row,*args,**kwargs):
        encoded.append(row['index'])
        return actual(job_dir,definition,row,*args,**kwargs)
    with patch.object(worker,'convert_item',observed):
        assert service.run(job)['completed']==2
    assert encoded==[2]
    assert inventory(first_dir)==previous['first_inventory']
    assert {p.name:(p.stat().st_dev,p.stat().st_ino) for p in first_dir.iterdir()}==before_ids
    assert not broker.snapshot()['leases']
    summary=service.verify(job)
    assert summary['status']=='complete' and summary['completed']==2
    with patch.object(worker,'run_process',side_effect=AssertionError('Export or rebackup launched FFmpeg')):
        target=service.export(job,root/'Результат Ω')
        assert all(sha(target/result['path'])==result['sha256'] for result in summary['outputs'])
        manifest=json.loads((target/'media-export.json').read_text(encoding='utf-8'))
        assert len(manifest['outputs'])==2 and manifest['job']==job
        assert not any(p in json.dumps(manifest) for p in previous['original_paths'])
        archive2=root/'snapshot-again'
        receipt2=create_backup(app,archive2)
        verify_backup(archive2,receipt2)
    assert inventory(archive)==previous['archive_inventory']
    assert inventory(root/previous['failed_stage'])==previous['failed_stage_inventory']
    return {'status':'PASS','encoded_on_resume':encoded,'first_inventory':inventory(first_dir),
            'output_hashes':{row['path']:row['sha256'] for row in summary['outputs']},
            'snapshot2_receipt':receipt2,'loaded':loaded()}


if __name__=='__main__':
    phase,root,*args=sys.argv[1:]
    root=Path(root)
    if phase=='setup':
        root.mkdir(parents=True,exist_ok=False)
        result=setup(root,*args)
    elif phase=='resume':
        result=resume(root,json.loads((root/'setup.json').read_text()))
    else:
        raise ValueError(phase)
    (root/(phase+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
    print(phase,'PASS')
