"""Read-only inspection must not acknowledge a stale library after lease exit."""
from contextlib import contextmanager
from types import SimpleNamespace
import pytest
from carr_library.audio import media_conversion as store

@pytest.mark.parametrize('count', [1, 2, 3])
@pytest.mark.parametrize('event', ['checkpoint-switch', 'release-switch', 'release-cancel', 'normal'])
def test_inspection_final_library_fence(tmp_path, monkeypatch, count, event):
    root = tmp_path / 'library'
    root.mkdir()
    service = store.MediaConversionService(root)
    files = []
    for i in range(count):
        path = tmp_path / f'Запис {i}.wav'
        path.write_bytes(bytes([i]) * (i+1))
        files.append(path)
    state = dict(last=False, stopped=False, released=False, switched=False)
    def switch():
        root.rename(tmp_path / 'old-library')
        root.mkdir()
        state['switched'] = True
    def checkpoint():
        if event == 'checkpoint-switch' and state['last'] and not state['switched']:
            switch()
    @contextmanager
    def admission(*args, **kwargs):
        try:
            yield SimpleNamespace(checkpoint=checkpoint)
        finally:
            state['released'] = True
            if event == 'release-switch':
                switch()
            elif event == 'release-cancel':
                state['stopped'] = True
    service._admission = admission
    def inspect(path, processor, *, cancelled):
        store.media_worker.check(cancelled)
        return path.name, path.read_bytes()
    monkeypatch.setattr(store.media_worker, 'inspect_file', inspect)
    progress = []
    def notify(done, total, message):
        progress.append((done, total))
        state['last'] = done == total
    kwargs = dict(cancelled=lambda:state['stopped'], progress=notify)
    if event.endswith('switch'):
        with pytest.raises(ValueError, match='selected media library has changed'):
            service.inspect(files, **kwargs)
    elif event == 'release-cancel':
        with pytest.raises(InterruptedError):
            service.inspect(files, **kwargs)
    else:
        assert service.inspect(files, **kwargs) == tuple((p.name,p.read_bytes()) for p in files)
    assert state['released'] and progress == [(i,count) for i in range(1,count+1)]
    assert all(p.read_bytes() == bytes([i])*(i+1) for i,p in enumerate(files))
