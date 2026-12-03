"""Assistant adapter regressions: no speech authority for voice-free rendering."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.assistant import production


@pytest.fixture
def boundary(tmp_path, monkeypatch):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    binary = tmp_path / 'reviewed-ffmpeg'
    monkeypatch.setattr(production, 'resolve_ffmpeg', lambda selected: binary)
    state = SimpleNamespace(roles=frozenset(), registry=object(), calls=[],
                            inventory='valid', engine=None)

    def renderer(plan, project, *, engine, ffmpeg, cancelled, on_status):
        assert ffmpeg == binary
        state.calls.append(plan)
        state.engine = engine
        project.mkdir()
        master = project / 'master.wav'
        master.write_bytes(b'a')
        other = project / 'timeline.json'
        other.write_bytes(b'{}')

        def row(path):
            data = path.read_bytes()
            return {'name': path.name, 'size': len(data), 'sha256': sha256(data).hexdigest()}

        files = [row(master), row(other)]
        if state.inventory == 'duplicate':
            files.append(dict(files[0]))
        elif state.inventory == 'boolean-size':
            files[0]['size'] = True
        elif state.inventory == 'missing-master':
            files.pop(0)
        elif state.inventory == 'wrong-checksum':
            files[0]['sha256'] = '0' * 64
        elif state.inventory == 'outside':
            master = output / 'unrelated.wav'
            master.write_bytes(b'x')
        return {'status': 'complete', 'output': str(master), 'files': files}

    adapter = production.LocalProduction(private, renderer=renderer)

    def plan(arguments, *, max_bytes, cancelled):
        assert max_bytes == 1024 ** 2
        return SimpleNamespace(synthesis_roles=state.roles, scenes=(),
            roles=(SimpleNamespace(name='Narrator', voice='fixture:voice'),),
            source_sha256='0' * 64, input_kind='script')

    monkeypatch.setattr(adapter, 'plan', plan)
    state.adapter = adapter
    state.output = output
    state.run = lambda: adapter({'operation_id': 'a' * 32,
        '_artifact_budget_bytes': 1024 ** 2}, output, lambda: False, lambda _: None)
    return state


def test_voice_free_project_does_not_initialize_speech_registry(boundary, monkeypatch):
    def unavailable(**kwargs):
        raise RuntimeError('Speech runtime is unavailable')

    monkeypatch.setattr(boundary.adapter, '_registry', unavailable)
    result = boundary.run()
    assert len(boundary.calls) == 1 and boundary.engine is None
    assert result['operation_id'] == 'a' * 32
    assert [Path(item).name for item in result['artifacts']] == ['master.wav', 'timeline.json']


def test_spoken_project_keeps_selected_registry(boundary, monkeypatch):
    boundary.roles = frozenset({'Narrator'})
    monkeypatch.setattr(boundary.adapter, '_registry', lambda **kwargs: boundary.registry)
    result = boundary.run()
    assert boundary.engine is boundary.registry
    assert result['output'] in result['artifacts']


@pytest.mark.parametrize('inventory, message', [
    ('duplicate', 'repeated an artifact path'),
    ('boolean-size', 'renderer checksum'),
    ('missing-master', 'omits the selected master'),
    ('wrong-checksum', 'renderer checksum'),
], ids=['duplicate', 'boolean-size', 'missing-master', 'wrong-checksum'])
def test_inconsistent_renderer_inventory_is_rejected(boundary, monkeypatch, inventory, message):
    monkeypatch.setattr(boundary.adapter, '_registry', lambda **kwargs: boundary.registry)
    boundary.inventory = inventory
    with pytest.raises(ValueError, match=message):
        boundary.run()


def test_master_outside_operation_is_rejected(boundary, monkeypatch):
    monkeypatch.setattr(boundary.adapter, '_registry', lambda **kwargs: boundary.registry)
    boundary.inventory = 'outside'
    with pytest.raises(PermissionError, match='outside its operation directory'):
        boundary.run()
