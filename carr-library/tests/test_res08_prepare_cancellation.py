"""Preparation cancellation must reach inventory and stop before the next phase."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import pytest
import carr_library.audio.media_conversion as mod


@pytest.mark.parametrize('point,next_phase', [
    ('entry', 'writer'), ('writer', 'ensure'), ('ensure', 'lock'),
    ('lock', 'inventory'), ('inventory', 'admission'),
    ('inventory-return', 'admission'), ('admission', 'preflight'),
    ('preflight', 'stage'),
])
def test_prepare_cancellation_boundary(tmp_path, monkeypatch, point, next_phase):
    calls = []
    stopped = point == 'entry'

    def cancelled():
        return stopped

    def phase(name):
        nonlocal stopped
        calls.append(name)
        if point == name:
            stopped = True

    class Choice:
        source = SimpleNamespace(bytes=100, processor=('a', 'b'))

    class Allowance:
        disk_bytes = 10000

    @contextmanager
    def writer(root):
        phase('writer')
        yield

    @contextmanager
    def lock(root, **kwargs):
        phase('lock')
        yield

    def jobs(*, cancelled=lambda: False):
        phase('inventory')
        mod.media_worker.check(cancelled)
        phase('inventory-return')
        return []

    @contextmanager
    def admission(*args, cancelled, **kwargs):
        phase('admission')
        yield SimpleNamespace(checkpoint=lambda: None)

    def preflight(*args, **kwargs):
        phase('preflight')

    def stage(*args, **kwargs):
        phase('stage')
        # Fail before any disk write even when replaying the old implementation.
        raise AssertionError('cancelled preparation must not create a stage')

    service = object.__new__(mod.MediaConversionService)
    service.library_root = tmp_path
    service.root = tmp_path
    service.ffmpeg = None
    monkeypatch.setattr(service, '_ensure', lambda: phase('ensure'))
    monkeypatch.setattr(service, '_current', lambda: None)
    monkeypatch.setattr(service, 'jobs', jobs)
    monkeypatch.setattr(service, '_admission', admission)
    monkeypatch.setattr(mod, 'MediaChoice', Choice)
    monkeypatch.setattr(mod, 'ConversionAllowance', Allowance)
    monkeypatch.setattr(mod, 'exclusive_writer', writer)
    monkeypatch.setattr(mod, 'project_lock', lock)
    monkeypatch.setattr(mod.media_worker, 'preflight_vorbis_choices', preflight)
    monkeypatch.setattr(mod.tempfile, 'mkdtemp', stage)
    with pytest.raises(InterruptedError):
        service.prepare([Choice()], allowance=Allowance(), cancelled=cancelled)
    assert next_phase not in calls
    assert list(Path(tmp_path).iterdir()) == []
