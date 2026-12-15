"""Exercise the shared adapter at real cancellation boundaries; no model inference."""
from hashlib import sha256
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import wave

import pytest

from carr_library.assistant import production as p
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio import production


@pytest.mark.parametrize('when', ['entry', 'registry', 'enumeration', None])
@pytest.mark.parametrize('explicit', [True, False])
def test_voice_discovery_cancellation(tmp_path, monkeypatch, when, explicit):
    root = tmp_path / 'private'
    root.mkdir()
    stopped = when == 'entry'
    seen = []
    def mark(stage):
        nonlocal stopped
        seen.append(stage)
        if when == stage:
            stopped = True
    def enumerate_voices():  # old compatible adapter deliberately has no cancellation keyword
        mark('enumeration')
        return ('fixture voice',)
    registry = SimpleNamespace(voices=enumerate_voices)
    adapter = p.LocalProduction(root, registry=registry, cancelled=lambda: stopped)
    def registry_lookup():
        mark('registry')
        return registry
    monkeypatch.setattr(adapter, '_registry', registry_lookup)
    kwargs = {'cancelled': lambda: stopped} if explicit else {}
    if when is None:
        assert adapter.voices(**kwargs) == ('fixture voice',)
        assert seen == ['registry', 'enumeration']
    else:
        with pytest.raises(InterruptedError):
            adapter.voices(**kwargs)
        assert seen == {'entry': [], 'registry': ['registry'],
                        'enumeration': ['registry', 'enumeration']}[when]


def _wav(path, frames):
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b'\x00\x00' * frames)
    data = path.read_bytes()
    return {'name': path.name, 'size': len(data), 'sha256': sha256(data).hexdigest()}


@pytest.mark.parametrize('when', ['entry', 'plan', 'root', 'project', 'ffmpeg',
    'broker', 'engine', 'render', 'output_path', 'artifact_path', 'stat', 'hash', 'hash_malformed_next', None])
def test_render_dispatch_cancellation(tmp_path, monkeypatch, when):
    from carr_library.operations import ResourceBroker
    private, output = tmp_path / 'private', tmp_path / 'output'
    private.mkdir()
    output.mkdir()
    project = output / ('audio-' + 'a' * 32)
    args = {'operation_id': 'a' * 32, '_artifact_budget_bytes': 2 * 1024 ** 2}
    seen = []
    stopped = when == 'entry'
    def mark(stage):
        nonlocal stopped
        seen.append(stage)
        if stage == when or (stage == 'hash' and when == 'hash_malformed_next'):
            stopped = True
    plan = SimpleNamespace(synthesis_roles={'Narrator'}, source_sha256='f' * 64,
                           input_kind='script', scenes=(),
                           roles=(SimpleNamespace(name='Narrator', voice='fixture:voice'),))
    def renderer(plan, destination, **kwargs):
        mark('render')
        destination.mkdir()
        records = [_wav(destination / 'master.wav', 80), _wav(destination / 'stem.wav', 160)]
        if when == 'hash_malformed_next':
            records[1] = None
        return {'status': 'complete', 'output': str(destination / 'master.wav'), 'files': records}
    adapter = p.LocalProduction(private, registry=object(), renderer=renderer)
    adapter._default_renderer = True  # exercise real default-renderer admission, not actual rendering
    def plan_lookup(*args, **kwargs):
        mark('plan')
        return plan
    def path_lookup(value, **kwargs):
        if Path(value) == output:
            mark('root')
        elif Path(value) == project:
            mark('project')
        elif Path(value) == project / 'master.wav':
            # first lookup is the returned master; second is the inventory entry
            mark('output_path' if 'output_path' not in seen else 'artifact_path')
        elif Path(value) == project / 'stem.wav':
            mark('stem_path')
        return real_path(value, **kwargs)
    def binary_lookup(value):
        mark('ffmpeg')
        return Path('fixture-ffmpeg')
    def broker_lookup(*args, **kwargs):
        mark('broker')
        return object()
    def engine_lookup(*, binary):
        assert binary == Path('fixture-ffmpeg')
        mark('engine')
        return object()
    real_path = p.local_path
    real_hash = p.sha256_file
    real_stat = p.regular_file
    def stat_lookup(path):
        mark('stat')
        return real_stat(path)
    def hash_lookup(path, **kwargs):
        # An adapter/hash implementation may notice cancellation only after returning.
        mark('hash')
        return real_hash(path, **{**kwargs, 'cancelled': lambda: False})
    monkeypatch.setattr(adapter, 'plan', plan_lookup)
    monkeypatch.setattr(adapter, '_registry', engine_lookup)
    monkeypatch.setattr(p, 'local_path', path_lookup)
    monkeypatch.setattr(p, 'resolve_ffmpeg', binary_lookup)
    monkeypatch.setattr(ResourceBroker, 'for_app', staticmethod(broker_lookup))
    monkeypatch.setattr(p, 'sha256_file', hash_lookup)
    monkeypatch.setattr(p, 'regular_file', stat_lookup)
    if when is None:
        result = adapter(args, output, lambda: stopped, lambda _: None)
        assert result['artifacts'] == [str(project / 'master.wav'), str(project / 'stem.wav')]
        assert result['source_sha256'] == plan.source_sha256
        assert seen.count('render') == 1
    else:
        with pytest.raises(RenderCancelled):
            adapter(args, output, lambda: stopped, lambda _: None)
        expected = ['plan', 'root', 'project', 'ffmpeg', 'broker', 'engine', 'render',
                    'output_path', 'artifact_path', 'stat', 'hash']
        assert seen == ([] if when == 'entry' else expected[:expected.index('hash' if when == 'hash_malformed_next' else when) + 1])
        if when in ('render', 'output_path', 'artifact_path', 'stat', 'hash', 'hash_malformed_next'):
            # Completed renderer output remains available for a later verified resume.
            assert (project / 'master.wav').is_file() and (project / 'stem.wav').is_file()
        else:
            assert not project.exists()


@pytest.mark.parametrize('signal', ['event', 'explicit', 'deadline', 'pause', 'cancel'])
def test_assistant_run_reaches_renderer_with_pure_control(tmp_path, monkeypatch, signal):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    from carr_library.assistant import production as adapter_module
    from carr_library.assistant import service as service_module
    from carr_library.operations import ResourceBroker

    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'output'
    output.mkdir()
    event, clock = Event(), [1_000_000_000]
    monkeypatch.setattr(service_module, 'perf_counter_ns', lambda: clock[0])
    monkeypatch.setattr(adapter_module, 'resolve_ffmpeg', lambda value: Path('fixture-ffmpeg'))
    monkeypatch.setattr(ResourceBroker, 'for_app', staticmethod(lambda *a, **k: object()))
    observer_calls, seen = [], []

    def observer():
        observer_calls.append('observer')
        return event.is_set()

    def renderer(*args, content_cancelled, **kwargs):
        before = len(observer_calls)
        assert content_cancelled() is False
        assert len(observer_calls) == before
        if signal == 'deadline':
            clock[0] += 1_000_000_000
        elif signal in ('pause', 'cancel'):
            getattr(service, signal)(identity)
        else:
            event.set()
        assert content_cancelled() is True
        assert len(observer_calls) == before
        seen.append('stopped')
        raise RenderCancelled('Pure content control stopped the renderer')

    monkeypatch.setattr(adapter_module, 'render_project', renderer)
    adapter = adapter_module.LocalProduction(app.root, renderer=renderer)
    service = AssistantService(app, production=adapter)
    script = production.parse_script('[pause 0.1]', title='Bounded Stop fixture').to_dict()
    identity = service.submit(Plan(Scope(output_root=output, max_seconds=1),
        (Step('audio.produce', {'script': script}),)))
    options = {'content_cancelled': event.is_set} if signal == 'explicit' else {}
    result = service.run(identity, cancelled=event.is_set if signal == 'event' else observer,
                         **options)
    assert result.status == ('cancelled' if signal == 'cancel' else 'paused'), result.message
    assert result.completed == 0 and result.results == ()
    assert seen == ['stopped'] and list(output.iterdir()) == []


@pytest.mark.parametrize('legacy', ['adapter', 'renderer'])
def test_injected_legacy_production_protocol_is_unchanged(tmp_path, monkeypatch, legacy):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    from carr_library.assistant import production as adapter_module

    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'output'
    output.mkdir()
    calls = []

    def old_adapter(arguments, destination, cancelled, progress):
        calls.append('adapter')
        raise RenderCancelled('Legacy adapter cancellation')

    def old_renderer(plan, destination, *, engine, ffmpeg, cancelled, on_status):
        calls.append('renderer')
        raise RenderCancelled('Legacy renderer cancellation')

    monkeypatch.setattr(adapter_module, 'resolve_ffmpeg', lambda value: Path('fixture-ffmpeg'))
    adapter = (old_adapter if legacy == 'adapter' else
               adapter_module.LocalProduction(app.root, renderer=old_renderer))
    service = AssistantService(app, production=adapter)
    script = production.parse_script('[pause 0.1]', title='Legacy Stop fixture').to_dict()
    identity = service.submit(Plan(Scope(output_root=output),
        (Step('audio.produce', {'script': script}),)))
    result = service.run(identity, content_cancelled=Event().is_set)
    assert result.status == 'paused' and result.completed == 0, result.message
    assert calls == [legacy] and list(output.iterdir()) == []
