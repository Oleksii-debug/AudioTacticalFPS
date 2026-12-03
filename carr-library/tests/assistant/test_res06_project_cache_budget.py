"""Bound the real project storage consumer of the assistant's reviewed ceiling.

No renderer, speech inference, or final product build is involved. Use actual
retained files (including staging and quarantine), and the native free-space
probe except in the two explicit low-space simulations.
"""
from types import SimpleNamespace

import pytest
from carr_library.assistant.production import LocalProduction
from carr_library.audio import jobs
from carr_library.audio.production import parse_script

MIB = 1024 ** 2


@pytest.mark.parametrize('form', ['text', 'typed'])
@pytest.mark.parametrize('declared,scope_mb', [(1, 1), (1, 4), (2, 1), (2, 4)])
@pytest.mark.parametrize('scenario', ['exact', 'above', 'retained-over', 'growth', 'restart', 'cancel'])
def test_assistant_cap_reaches_actual_cache_reserve(tmp_path, form, declared, scope_mb, scenario):
    private, project = tmp_path / 'private', tmp_path / 'project'
    private.mkdir()
    project.mkdir()
    source = tmp_path / 'source.txt'
    script = f'[output disk_budget_mb={declared}]\n[pause 0.1]'
    source.write_bytes(script.encode('utf-8'))
    original = source.read_bytes()
    manual = parse_script(script)
    args = ({'text': script, 'input_kind': 'script', 'title': manual.title}
            if form == 'text' else {'script': manual.to_dict()})
    plan = LocalProduction(private).plan(args, max_bytes=scope_mb * MIB)
    cap = min(declared, scope_mb) * MIB
    assert plan.disk_budget_bytes == cap

    cache_dir = project / 'cache'
    retained = [cache_dir / 'retained.wav', cache_dir / 'quarantine' / 'corrupt.wav',
                project / 'assets' / 'take.wav', project / 'unfinished' / 'partial.wav']
    for path in retained:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'\x00' * 1024)
    stage = retained[-1]
    if scenario == 'retained-over':
        stage.write_bytes(b'\x00' * (cap - 3072 + 1))
    else:
        stage.write_bytes(b'\x00' * (cap - 3072 - 4096))
    used = sum(path.stat().st_size for path in retained)
    stopped = False
    def cancelled():
        return stopped
    cache = jobs.ChunkCache(cache_dir, budget_root=project,
                           disk_budget_bytes=plan.disk_budget_bytes, cancelled=cancelled)
    assert cache.used == used and jobs.storage_bytes(project) == used
    if scenario == 'exact':
        cache.reserve(4096)
        assert cache.used + 4096 == cap
    elif scenario == 'above':
        with pytest.raises(RuntimeError, match='project disk budget'):
            cache.reserve(4097)
    elif scenario == 'retained-over':
        with pytest.raises(RuntimeError, match='project disk budget'):
            cache.reserve(0)
    elif scenario == 'growth':
        # A concurrent local stage can grow after admission; reserve recounts.
        with stage.open('ab') as stream:
            stream.write(b'\x00' * 4097)
        with pytest.raises(RuntimeError, match='project disk budget'):
            cache.reserve(0)
        assert cache.used == cap + 1
    elif scenario == 'restart':
        reopened = jobs.ChunkCache(cache_dir, budget_root=project,
                                   disk_budget_bytes=plan.disk_budget_bytes)
        assert reopened.used == used
        with pytest.raises(RuntimeError, match='project disk budget'):
            reopened.reserve(4097)
    else:
        stopped = True
        with pytest.raises(jobs.RenderCancelled):
            cache.reserve(0)
    assert source.read_bytes() == original
    assert all(path.is_file() for path in retained)
    assert not list(private.iterdir())


@pytest.mark.parametrize('free_delta', [-1, 0])
@pytest.mark.parametrize('form', ['text', 'typed'])
def test_free_space_safety_margin_is_independent_of_reviewed_cap(tmp_path, monkeypatch, free_delta, form):
    private, project = tmp_path / 'private', tmp_path / 'project'
    private.mkdir()
    project.mkdir()
    script = '[output disk_budget_mb=2]\n[pause 0.1]'
    args = ({'text': script, 'input_kind': 'script'} if form == 'text' else
            {'script': parse_script(script).to_dict()})
    plan = LocalProduction(private).plan(args, max_bytes=8 * MIB)
    cache = jobs.ChunkCache(project / 'cache', budget_root=project,
                           disk_budget_bytes=plan.disk_budget_bytes)
    assert cache.disk_budget_bytes == 2 * MIB
    requested = 4096
    monkeypatch.setattr(jobs.shutil, 'disk_usage', lambda path: SimpleNamespace(
        free=requested + 16 * MIB + free_delta))
    if free_delta < 0:
        with pytest.raises(OSError, match='not enough free space'):
            cache.reserve(requested)
    else:
        cache.reserve(requested)
    assert cache.used == 0
