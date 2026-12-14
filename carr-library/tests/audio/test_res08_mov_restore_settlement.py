"""MOV restoration settlement with a persisted partial media job (including historical wheels)."""
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import wave
import zipfile

import pytest
from carr_library import __file__ as package_file
from carr_library.application import LibraryApp
from carr_library.audio import media_conversion as store, media_worker as worker
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceCancelled, ResourceLimits


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def open_service(root):
    app = LibraryApp(root / 'Бібліотека Ω')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256 * 1024**2, min_free_disk_bytes=0))
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None
    return app, MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker), broker


def prepare_saved(root):
    root.mkdir()
    first, pcm, second = [root / n for n in ('Перший Ω.wav', 'PCM.wav', 'Другий Ω.m4a')]
    for path, value in ((first, 1000), (pcm, 3000)):
        with wave.open(str(path), 'wb') as out:
            out.setparams((1, 2, 24000, 0, 'NONE', ''))
            out.writeframes(struct.pack('<h', value) * 4800)
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None
    subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-n',
        '-i', str(pcm), '-c:a', 'aac', '-b:a', '64k', str(second)], check=True, timeout=30)
    app, service, broker = open_service(root)
    app.create_workspace('Synthetic persisted MOV recovery')
    inspected = service.inspect([first, second])
    assert inspected[1].container == 'mov'
    preset = ConversionPreset(sample_rate=24000, channels=1)
    job_id = service.prepare([MediaChoice(i, i.streams[0].index, preset) for i in inspected],
        allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    stop = threading.Event()
    with pytest.raises(InterruptedError):
        service.run(job_id, cancelled=stop.is_set,
            progress=lambda done, total, state: stop.set() if done == 1 else None)
    job = service.root / job_id
    summary = service.verify(job_id)
    assert summary['status'] == 'cancelled' and summary['completed'] == 1
    assert not (job / 'results/000002').exists()
    first_dir = job / 'results/000001'
    saved = {'job': job_id, 'sources': [first.name, second.name],
        'originals': [digest(first), digest(second)], 'summary': summary,
        'first': digest(first_dir / summary['outputs'][0]['path']),
        'receipt': digest(first_dir / 'receipt.json'), 'definition': digest(job / 'definition.json')}
    (root / 'saved.json').write_text(json.dumps(saved, ensure_ascii=False), encoding='utf-8')
    assert broker.snapshot()['leases'] == []
    return saved


def verify_installed_payload(wheel):
    package = Path(package_file).resolve().parent
    assert package.is_relative_to(Path(sys.prefix).resolve()), package
    with zipfile.ZipFile(wheel) as archive:
        assert archive.testzip() is None
        expected = {name: sha256(archive.read(name)).hexdigest() for name in archive.namelist()
            if name.startswith('carr_library/') and not name.endswith('/')}
    actual = {f'carr_library/{p.relative_to(package).as_posix()}': digest(p)
        for p in package.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    assert expected == actual
    return {'wheel': digest(wheel), 'package_files': len(expected),
        'manifest': sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()}


@pytest.mark.parametrize('fault', ['normal', 'late-stop', 'restore-error', 'read-error', 'read-stop'])
def test_res08_mov_restore_settlement_on_saved_batch(tmp_path, monkeypatch, fault):
    root = tmp_path / 'Дані Ω'
    old_python = os.environ.get('RES08_LEGACY_PYTHON')
    if old_python:
        wheel = Path(os.environ['RES08_LEGACY_WHEEL'])
        subprocess.run([old_python, '-I', '-B', str(Path(__file__).resolve()),
            '--prepare', str(root), str(wheel)], check=True, timeout=30)
    else:
        prepare_saved(root)
    saved = json.loads((root / 'saved.json').read_text(encoding='utf-8'))
    # The producer's application is gone. Read the persisted checkpoint with
    # the current runtime, not a result object from the producer.
    app, service, broker = open_service(root)
    job_id = saved['job']; job = service.root / job_id
    assert service.verify(job_id) == saved['summary']
    definition = service.definition(job_id)
    retained = [job / row['retained'] for row in definition['inputs']]
    sources = [root / name for name in saved['sources']]
    first_dir = job / 'results/000001'
    first_audio = first_dir / saved['summary']['outputs'][0]['path']
    assert [digest(p) for p in retained] == [digest(p) for p in sources] == saved['originals']
    assert digest(first_audio) == saved['first'] and digest(first_dir / 'receipt.json') == saved['receipt']
    stop = threading.Event()
    read_error = OSError(errno.EIO, 'controlled primary MOV read error')
    restore_error = OSError(errno.EIO, 'controlled MOV position restoration error')
    original_extent, original_convert, original_recipe, original_run = (
        worker.check_mov_extent, worker.convert_item, worker.lossless_pcm_recipe, worker._run)
    active, restores, reads, after_recipe, after_process, encoded = [], [], [], [], [], []
    boundary = []

    class Reader:
        def __init__(self, stream):
            self.stream = stream
            self.position = stream.tell()
            assert self.position == retained[1].stat().st_size

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            value = self.stream.read(size)
            reads.append(size)
            if len(reads) == 1:
                if fault == 'read-error':
                    raise read_error
                if fault == 'read-stop':
                    stop.set()
            return value

        def seek(self, offset, *args):
            result = self.stream.seek(offset, *args)
            if not args and offset == self.position:
                restores.append(offset)
                if fault != 'normal':
                    boundary.append(True)
                if fault == 'late-stop':
                    stop.set()
                if fault in ('restore-error', 'read-error', 'read-stop'):
                    raise restore_error
            return result

    def extent(stream, **kwargs):
        return original_extent(Reader(stream), **kwargs) if active == [2] else original_extent(stream, **kwargs)

    def convert(job_path, definition, row, *args, **kwargs):
        active.append(row['index'])
        try:
            result = original_convert(job_path, definition, row, *args, **kwargs)
            encoded.append(row['index'])
            return result
        finally:
            active.pop()

    def recipe(*args, **kwargs):
        if boundary and active == [2]:
            after_recipe.append(True)
        return original_recipe(*args, **kwargs)

    def run(*args, **kwargs):
        if boundary and active == [2]:
            after_process.append(True)
        return original_run(*args, **kwargs)

    error = None
    with monkeypatch.context() as patch:
        patch.setattr(worker, 'check_mov_extent', extent)
        patch.setattr(worker, 'convert_item', convert)
        patch.setattr(worker, 'lossless_pcm_recipe', recipe)
        patch.setattr(worker, '_run', run)
        if fault == 'normal':
            assert service.run(job_id)['completed'] == 2
        else:
            with pytest.raises(Exception) as caught:
                service.run(job_id, cancelled=stop.is_set)
            error = caught.value
    assert len(restores) == 1 and reads
    checkpoint = service.verify(job_id)
    assert broker.snapshot()['leases'] == []
    if fault == 'normal':
        assert checkpoint['status'] == 'complete' and checkpoint['completed'] == 2 and encoded == [2]
    else:
        assert checkpoint['completed'] == 1 and not (job / 'results/000002').exists() and encoded == []
    assert digest(first_audio) == saved['first'] and digest(first_dir / 'receipt.json') == saved['receipt']
    assert not list(job.glob('.work-*'))
    # Resume in another ordinary application; keep the saved first result and
    # verify the original definition and retained input bytes through export.
    del app, service
    _, reopened, broker = open_service(root)
    assert reopened.verify(job_id) == checkpoint
    resumed = []

    def observe_resume(job_path, definition, row, *args, **kwargs):
        resumed.append(row['index'])
        return original_convert(job_path, definition, row, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(worker, 'convert_item', observe_resume)
        assert reopened.run(job_id)['completed'] == 2
    final = reopened.verify(job_id)
    assert final['status'] == 'complete' and resumed == ([] if fault == 'normal' else [2])
    assert digest(first_audio) == saved['first'] and digest(first_dir / 'receipt.json') == saved['receipt']
    assert digest(job / 'definition.json') == saved['definition']
    assert [digest(p) for p in retained] == [digest(p) for p in sources] == saved['originals']
    output = reopened.export(job_id, tmp_path / 'Готовий Ω експорт')
    assert [digest(output / r['path']) for r in final['outputs']] == [r['sha256'] for r in final['outputs']]
    assert broker.snapshot()['leases'] == []
    if fault == 'normal':
        assert not after_recipe and not after_process
        return
    chain = [error]
    while chain[-1].__cause__ is not None:
        chain.append(chain[-1].__cause__)
    primary = chain[-1]
    notes = getattr(primary, '__notes__', ())
    print(fault, 'status', checkpoint['status'], 'primary', type(primary).__name__, str(primary),
        'recipe_after', len(after_recipe), 'process_after', len(after_process), 'notes', notes, 'resume', resumed, flush=True)
    assert not after_recipe and not after_process
    if fault in ('late-stop', 'read-stop'):
        assert isinstance(error, InterruptedError) and isinstance(primary, (InterruptedError, ResourceCancelled))
        assert checkpoint['status'] == 'cancelled'
    elif fault == 'read-error':
        assert error is read_error and checkpoint['status'] == 'failed'
    else:
        assert error is restore_error and checkpoint['status'] == 'failed'
    assert any('Media reader position restoration also failed: OSError' in note for note in notes) is (fault in ('read-error', 'read-stop'))


if __name__ == '__main__':
    assert len(sys.argv) == 4 and sys.argv[1] == '--prepare'
    root, wheel = map(Path, sys.argv[2:])
    before = verify_installed_payload(wheel)
    saved = prepare_saved(root)
    assert verify_installed_payload(wheel) == before
    print(json.dumps({'historical_installed': before, 'first': saved['first'],
        'checkpoint': saved['summary']['status'], 'completed': saved['summary']['completed']}, ensure_ascii=False), flush=True)
