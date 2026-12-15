"""Late Stop must not dispatch another local runtime or publication."""
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.audio import book_audio as audio
from carr_library import operations


@pytest.mark.parametrize('mode', ['stop', 'close'])
@pytest.mark.parametrize('phase, forbidden', [
    ('progress', 'lock'),
    ('retained-progress', 'export'),
    ('unlock', 'ffmpeg'),
    ('ffmpeg', 'project'),
    ('ffmpeg-missing', 'project'),
    ('project', 'engine'),
    ('engine', 'render'),
    ('render', 'export'),
])
def test_late_stop_does_not_dispatch_next_stage(tmp_path, monkeypatch, mode, phase, forbidden):
    rows, calls = exercise(tmp_path, monkeypatch, phase, mode)
    assert [row['index'] for row in rows] == [1]
    assert ('published', 1) in calls
    assert (forbidden, 2) not in calls
    assert not any(index == 3 for _, index in calls)
    if phase == 'render':
        assert calls.count(('lock', 2)) == 1


def test_without_stop_dispatches_all_parts(tmp_path, monkeypatch):
    rows, calls = exercise(tmp_path, monkeypatch, None, 'stop')
    assert [row['index'] for row in rows] == [1, 2, 3]
    assert [index for action, index in calls if action == 'render'] == [1, 2, 3]
    assert [index for action, index in calls if action == 'published'] == [1, 2, 3]


def exercise(tmp_path, monkeypatch, phase, mode):
    service = object.__new__(audio.BookAudioService)
    service._closed = Event()
    service.library = SimpleNamespace(root=tmp_path)
    service.ffmpeg = 'fixture'
    service._validate = lambda *a: None
    service._document = lambda *a: object()
    stopped = Event()
    calls = []
    current = 0

    def hit(action):
        calls.append((action, current))
        if current == 2 and action == phase:
            (service._closed if mode == 'close' else stopped).set()

    def paths(identity):
        nonlocal current
        current = int(identity)
        hit('paths')
        return None, None, tmp_path / identity

    def project(index):
        hit('project')
        return index

    plan = SimpleNamespace(id='plan', fingerprint='fp', parts=(1, 2, 3),
                           job_id=str, project=project)
    review = SimpleNamespace(prepared=True, fingerprint='approval',
                             output_parent=str(tmp_path), parent_identity=(1, 2))
    service.load = lambda identity: plan
    service.review = lambda *a, **k: review
    service.managed = SimpleNamespace(paths=paths)

    @contextmanager
    def lock(*a, **k):
        hit('lock')
        yield
        hit('unlock')

    def saved(*a, **k):
        hit('cache')
        return {'run_key': 'retained'} if current == 2 and phase == 'retained-progress' else None

    def ffmpeg(value):
        hit('ffmpeg')
        if phase == 'ffmpeg-missing' and current == 2:
            hit('ffmpeg-missing')
            return None
        return Path(value)

    def engine():
        hit('engine')
        return object()

    def render(*a, **k):
        hit('render')
        return {'run_key': str(current)}

    def export(*a, **k):
        hit('export')
        hit('published')
        return {'status': 'complete', 'destination': str(tmp_path / str(current))}

    def progress(message):
        hit('retained-progress' if message.startswith('Retained') else 'progress')

    service._saved_completion = saved
    service._engine = engine
    service.renderer = render
    monkeypatch.setattr(audio, 'resolve_ffmpeg', ffmpeg)
    monkeypatch.setattr(audio, 'project_lock', lock)
    monkeypatch.setattr(audio, 'export_part', export)
    monkeypatch.setattr(operations, 'ResourceBroker',
                        SimpleNamespace(for_app=lambda *a, **k: SimpleNamespace(
                            limits=operations.ResourceLimits())))
    rows = service.run(plan.id, tmp_path, approval='approval',
                       cancelled=stopped.is_set, progress=progress)
    return rows, calls
