"""The actual resource broker cancellation type is not InterruptedError."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import threading

import pytest
from carr_library.audio import book_audio as audio
from carr_library import operations


@pytest.mark.parametrize('stop_at', [1, 2, 3])
@pytest.mark.parametrize('phase', ['reserve/cache', 'render', 'export'])
def test_resource_cancel_retains_completed_parts(monkeypatch, tmp_path, stop_at, phase):
    rows = exercise(monkeypatch, tmp_path, stop_at, phase, True)
    assert [row['index'] for row in rows] == list(range(1, stop_at))


@pytest.mark.parametrize('phase', ['reserve/cache', 'render', 'export'])
def test_unrelated_resource_cancel_remains_an_error(monkeypatch, tmp_path, phase):
    with pytest.raises(operations.ResourceCancelled, match='resource cancellation'):
        exercise(monkeypatch, tmp_path, 2, phase, False)


def exercise(monkeypatch, tmp_path, stop_at, phase, explicitly_stop):
    service = object.__new__(audio.BookAudioService)
    service._closed = threading.Event()
    service.library = SimpleNamespace(root=tmp_path)
    service.ffmpeg = 'fixture'
    service._engine = lambda: object()
    service._validate = lambda *a: None
    service._document = lambda *a: object()
    plan = SimpleNamespace(id='plan', fingerprint='fp', parts=(1, 2, 3),
                           job_id=str, project=lambda i: i)
    review = SimpleNamespace(prepared=True, fingerprint='approval', output_parent=str(tmp_path),
                             parent_identity=(1, 2))
    service.load = lambda identity: plan
    service.review = lambda *a, **k: review
    service.managed = SimpleNamespace(paths=lambda identity: (None, None, tmp_path / identity))
    stopped = False
    def check(current_phase, index):
        nonlocal stopped
        if current_phase == phase and index == stop_at:
            stopped = explicitly_stop
            raise operations.ResourceCancelled('injected resource cancellation')
    def saved(plan, index, *a, **k):
        check('reserve/cache', index)
        return None
    def render(index, *a, **k):
        check('render', index)
        return {'run_key': str(index)}
    def export(plan, index, *a, **k):
        check('export', index)
        return {'status': 'complete'}
    service._saved_completion = saved
    service.renderer = render
    monkeypatch.setattr(audio, 'resolve_ffmpeg', Path)
    monkeypatch.setattr(audio, 'project_lock', lambda *a, **k: nullcontext())
    monkeypatch.setattr(audio, 'export_part', export)
    monkeypatch.setattr(operations, 'ResourceBroker', SimpleNamespace(
        for_app=lambda *a, **k: SimpleNamespace(limits=operations.ResourceLimits())))
    return service.run(plan.id, tmp_path, approval='approval', cancelled=lambda: stopped)
