"""Synthetic two-process ordinary installed conversion/reopen/resume/export probe."""
import argparse
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import struct
import subprocess
import sys
import threading
import wave
import zipfile

import carr_library
from carr_library.application import LibraryApp
from carr_library.audio import media_worker as worker
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write_wav(path, value):
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, 24000, 0, 'NONE', ''))
        out.writeframes(struct.pack('<h', value) * 4800)


def identity(wheel):
    package = Path(carr_library.__file__).resolve().parent
    assert package.is_relative_to(Path(sys.prefix).resolve()), package
    with zipfile.ZipFile(wheel) as archive:
        assert archive.testzip() is None
        expected = {name: digest(archive.read(name)) for name in archive.namelist()
                    if name.startswith('carr_library/') and not name.endswith('/')}
    actual = {f'carr_library/{p.relative_to(package).as_posix()}': digest(p.read_bytes())
              for p in package.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    assert expected == actual, (set(expected) ^ set(actual), [n for n in expected if actual.get(n) != expected[n]])
    return {'wheel_sha256': digest(wheel.read_bytes()), 'package': str(package),
            'payload_files': len(expected), 'payload_manifest_sha256': digest(json.dumps(expected, sort_keys=True).encode()),
            'python': sys.version, 'version': metadata.version('universal-research-library')}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['prepare', 'resume'])
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--wheel', type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    before = identity(args.wheel)
    lib = root / 'Бібліотека Ω'
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None
    if args.phase == 'prepare':
        root.mkdir()
        first = root / 'Перший Ω.wav'
        pcm = root / 'PCM.wav'
        second = root / 'Другий Ω.aiff'
        write_wav(first, 1000)
        write_wav(pcm, 3000)
        subprocess.run([str(ffmpeg), '-nostdin', '-hide_banner', '-v', 'error', '-n',
                        '-i', str(pcm), '-c:a', 'pcm_s16be', str(second)], check=True, timeout=30)
        app = LibraryApp(lib)
        app.create_workspace('Synthetic installed media recovery')
    else:
        app = LibraryApp(lib)
        saved = json.loads((root / 'probe-state.json').read_text())
        first, second = [root / n for n in saved['source_names']]
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker)
    if args.phase == 'prepare':
        sources = [first, second]
        inspected = service.inspect(sources)
        original = [digest(p.read_bytes()) for p in sources]
        assert [x.sha256 for x in inspected] == original
        preset = ConversionPreset(sample_rate=24000, channels=1)
        job_id = service.prepare([MediaChoice(i, i.streams[0].index, preset) for i in inspected],
                                 allowance=ConversionAllowance(disk_bytes=32*1024**2))
        stop = threading.Event()
        def progress(done, total, state):
            if done == 1:
                stop.set()
        try:
            service.run(job_id, cancelled=stop.is_set, progress=progress)
        except InterruptedError:
            pass
        else:
            raise AssertionError('Stop failed to cancel partial run')
        result = service.verify(job_id)
        assert result['status'] == 'cancelled' and result['completed'] == 1
        job = service.root / job_id
        first_dir = job / 'results/000001'
        first_audio = first_dir / result['outputs'][0]['path']
        assert not (job / 'results/000002').exists()
        saved = {'job_id': job_id, 'source_names':[p.name for p in sources], 'original':original,
                 'first': digest(first_audio.read_bytes()), 'receipt': digest((first_dir/'receipt.json').read_bytes()),
                 'definition':digest((job/'definition.json').read_bytes()), 'before':result}
        (root/'probe-state.json').write_text(json.dumps(saved, ensure_ascii=False))
        assert [digest(p.read_bytes()) for p in sources] == original
        observation = {'status': result['status'], 'completed':result['completed'], 'first_sha256':saved['first']}
    else:
        job_id = saved['job_id']; job = service.root / job_id
        assert service.verify(job_id) == saved['before']
        called = []
        original_convert = worker.convert_item
        def observe(job_path, definition, row, *a, **k):
            called.append(row['index'])
            return original_convert(job_path, definition, row, *a, **k)
        worker.convert_item = observe
        try:
            assert service.run(job_id)['completed'] == 2
        finally:
            worker.convert_item = original_convert
        assert called == [2]
        result = service.verify(job_id)
        assert result['status'] == 'complete' and result['completed'] == 2
        first_dir = job/'results/000001'
        assert digest((first_dir/result['outputs'][0]['path']).read_bytes()) == saved['first']
        assert digest((first_dir/'receipt.json').read_bytes()) == saved['receipt']
        assert digest((job/'definition.json').read_bytes()) == saved['definition']
        assert [digest(p.read_bytes()) for p in (first,second)] == saved['original']
        assert [digest((job/r['retained']).read_bytes()) for r in service.definition(job_id)['inputs']] == saved['original']
        output = service.export(job_id,root/'Готовий Ω експорт')
        hashes = [digest((output/r['path']).read_bytes()) for r in result['outputs']]
        assert hashes == [r['sha256'] for r in result['outputs']]
        observation = {'status':result['status'],'completed':result['completed'],'resumed':called,
                       'export_sha256':hashes,'first_receipt_unchanged':True,'originals_unchanged':True}
    assert broker.snapshot()['leases'] == []
    after = identity(args.wheel)
    assert before == after
    package = Path(carr_library.__file__).resolve().parent
    modules = {}
    for name, module in list(sys.modules.items()):
        if name != 'carr_library' and not name.startswith('carr_library.'):
            continue
        path = getattr(module,'__file__',None)
        if path is None: continue
        p = Path(path).resolve(); assert p.is_relative_to(package), p
        raw = p.read_bytes()
        modules[f'carr_library/{p.relative_to(package).as_posix()}'] = hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    (root/f'loaded-{args.phase}.json').write_text(json.dumps(dict(sorted(modules.items())),indent=2)+'\n')
    print(json.dumps({'phase':args.phase, 'identity':before, 'observation':observation,
                      'loaded_modules':len(modules),'leases':0,'installed_payload_unchanged':True,
                      'ffmpeg_version':subprocess.check_output([str(ffmpeg),'-version'],text=True).splitlines()[0],
                      'filelock':metadata.version('filelock')}, ensure_ascii=False))

if __name__ == '__main__':
    main()
