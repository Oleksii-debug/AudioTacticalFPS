"""Preserve accepted book rows for native renderer and publication cancellation."""
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import book_audio as module
from carr_library.audio.jobs import RenderCancelled, check_cancelled
from carr_library.operations import ResourceCancelled


@pytest.fixture
def context(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    dest = tmp_path / 'exports'
    root.mkdir()
    dest.mkdir()
    plan = SimpleNamespace(id='plan', fingerprint='plan-fingerprint', parts=(1, 2, 3),
                           job_id=lambda i: str(i), project=lambda i: i)
    service = module.BookAudioService.__new__(module.BookAudioService)
    service.library = SimpleNamespace(root=root)
    service.load = lambda identity: plan
    service._closed = Event()
    service._stopping = lambda cb: service._closed.is_set() or cb()
    service._validate = lambda plan, cb, guard: guard()
    service._document = lambda plan, index: {'index': index}
    service.review = lambda *a, **k: SimpleNamespace(prepared=True, fingerprint='review',
        output_parent=str(dest), parent_identity=(1, 2))
    service.ffmpeg = 'fixture'
    service._engine = lambda: object()
    control = {'stage': None, 'mode': 'stop', 'exception': RenderCancelled}
    stopped = Event()
    visits = []
    receipt_tokens = []
    content_queries = []

    def paths(identity):
        audio = root / identity / 'audio'
        audio.mkdir(parents=True, exist_ok=True)
        return audio.parent, audio.parent / 'project.json', audio

    def inject(stage, index, cancelled):
        visits.append((stage, index))
        if index != 2 or control['stage'] != stage:
            return
        if control['mode'] == 'stop':
            stopped.set()
        elif control['mode'] == 'close':
            service._closed.set()
        if control['exception'] is RenderCancelled and control['mode'] != 'unexpected':
            check_cancelled(cancelled)
            raise AssertionError('check_cancelled must raise')
        raise control['exception']('injected stop')

    def saved(plan, index, audio, *, broker, cancelled, source_guard, content_cancelled=None):
        inject('saved', index, cancelled)
        content_queries.append(content_cancelled)
        file = audio / 'master.wav'
        return {'run_key': str(index), 'sha256': sha256(file.read_bytes()).hexdigest()} if file.exists() else None

    def render(index, audio, *, cancelled, **kwargs):
        inject('render', index, cancelled)
        with wave.open(str(audio / 'master.wav'), 'wb') as stream:
            stream.setparams((1, 2, 24000, 240, 'NONE', 'not compressed'))
            stream.writeframes(bytes([index, 0]) * 240)
        return {'run_key': str(index), 'sha256': sha256((audio / 'master.wav').read_bytes()).hexdigest()}

    def export(plan, index, result, audio, destination, parent_identity, *, broker, cancelled, source_guard,
               content_cancelled=None, receipt_token):
        assert receipt_token is not None
        assert all(receipt_token is not prior for prior in receipt_tokens)
        receipt_tokens.append(receipt_token)
        assert content_cancelled is content_queries[-1] and callable(content_cancelled)
        inject('export', index, cancelled)
        target = destination / str(index)
        target.mkdir(exist_ok=True)
        file = target / 'master.wav'
        reused = file.exists()
        if not reused:
            file.write_bytes((audio / 'master.wav').read_bytes())
        assert sha256(file.read_bytes()).hexdigest() == result['sha256']
        return {'status': 'complete', 'destination': str(target), 'reused': reused}

    service.managed = SimpleNamespace(paths=paths)
    service._saved_completion = saved
    service.renderer = render
    monkeypatch.setattr(module, 'resolve_ffmpeg', lambda value: Path(value))
    monkeypatch.setattr(module, 'project_lock', lambda *a, **k: nullcontext())
    monkeypatch.setattr(module, 'export_part', export)
    from carr_library import operations
    monkeypatch.setattr(operations, 'ResourceBroker', SimpleNamespace(
        for_app=lambda *a, **k: SimpleNamespace(limits=operations.ResourceLimits())))
    def run():
        return service.run(plan.id, dest, approval='review', cancelled=stopped.is_set)
    return SimpleNamespace(run=run, control=control, visits=visits, dest=dest, root=root,
                           stopped=stopped, service=service)


@pytest.mark.parametrize('stage', ['saved', 'render', 'export'])
@pytest.mark.parametrize('mode', ['stop', 'close'])
def test_native_stop_preserves_accepted_rows_and_resumes(context, stage, mode):
    context.control.update(stage=stage, mode=mode)
    result = context.run()
    assert [row['index'] for row in result] == [1]
    assert result[0]['status'] == 'complete'
    assert not any(i == 3 for _, i in context.visits)
    file = context.dest / '1' / 'master.wav'
    identity = (sha256(file.read_bytes()).hexdigest(), file.stat().st_mtime_ns)
    context.control['stage'] = None
    context.stopped.clear()
    context.service._closed.clear()
    context.visits.clear()
    result = context.run()
    assert [row['index'] for row in result] == [1, 2, 3]
    assert result[0]['retained_completion'] and result[0]['reused']
    assert ('render', 1) not in context.visits
    assert (sha256(file.read_bytes()).hexdigest(), file.stat().st_mtime_ns) == identity
    if stage == 'export':
        assert result[1]['retained_completion']
        assert ('render', 2) not in context.visits


@pytest.mark.parametrize('stage', ['saved', 'render', 'export'])
def test_unexpected_native_cancellation_is_not_swallowed(context, stage):
    context.control.update(stage=stage, mode='unexpected')
    with pytest.raises(RenderCancelled):
        context.run()
    assert (context.dest / '1' / 'master.wav').is_file()
    assert not any(i == 3 for _, i in context.visits)


@pytest.mark.parametrize('kind', [InterruptedError, ResourceCancelled])
def test_prior_stop_contract_remains(context, kind):
    context.control.update(stage='render', exception=kind)
    result = context.run()
    assert [row['index'] for row in result] == [1]


def test_all_parts_acknowledged_without_stop(context):
    assert [row['index'] for row in context.run()] == [1, 2, 3]
