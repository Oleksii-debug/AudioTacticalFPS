"""Distinct opt-in AVX2 runtime and pre-load CPU-state guard (synthetic only)."""
import ast
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.operations import broker


def test_new_variant_has_distinct_inventory_and_existing_pins_never_switch(tmp_path):
    native = tmp_path / omni._AVX2_NATIVE
    native.mkdir(parents=True)
    name, assets = omni._runtime_spec('CPU', root=tmp_path)
    assert name == omni._AVX2_NATIVE
    assert len(assets) == 6
    assert assets[name + '/libomnivoice.dll'] == omni._AVX2_DLL_SHA256
    assert assets[name + '/capability.exe'] == omni._AVX2_OBSERVER_SHA256
    assert {k: v for k, v in assets.items() if not k.startswith(name + '/')} == {
        k: v for k, v in omni._ASSETS.items() if not k.startswith(omni._NATIVE + '/')}
    identity = omni.digest(assets)
    (tmp_path / omni._CPU_NATIVE).mkdir(parents=True)
    other, baseline = omni._runtime_spec('CPU', root=tmp_path)
    assert other == omni._CPU_NATIVE
    assert len({identity, omni.digest(baseline), omni.digest(omni._ASSETS)}) == 3
    assert omni._runtime_spec('CPU', runtime_sha=identity, root=tmp_path) == (name, assets)
    assert omni._runtime_spec('CPU', runtime_sha=omni.digest(baseline), root=tmp_path) == (other, baseline)
    assert omni._runtime_spec('CPU', runtime_sha=omni.digest(omni._ASSETS), root=tmp_path) == (omni._NATIVE, omni._ASSETS)
    native.rmdir()
    assert omni._runtime_spec('CPU', runtime_sha=identity, root=tmp_path) == (name, assets)


@pytest.mark.parametrize('device', ['Vulkan0', 'Vulkan12', None])
def test_optimized_identity_is_cpu_only(tmp_path, device):
    (tmp_path / omni._AVX2_NATIVE).mkdir(parents=True)
    _, assets = omni._runtime_spec('CPU', root=tmp_path)
    with pytest.raises(ModelManifestError, match='not reviewed'):
        omni._runtime_spec(device, runtime_sha=omni.digest(assets))


@pytest.mark.parametrize('allowed,expected', [(None, '1'), (1, '1'), (2, '2'), (4, '2')])
def test_optimized_pack_uses_current_broker_budget(monkeypatch, allowed, expected):
    monkeypatch.setattr(broker, 'current_cpu_allowance', lambda: allowed)
    assert omni._worker_cpu_slots('CPU', omni._AVX2_NATIVE) == expected


def test_zero_cpu_budget_refuses_optimized_worker(monkeypatch):
    monkeypatch.setattr(broker, 'current_cpu_allowance', lambda: 0)
    with pytest.raises(omni.EngineUnavailable):
        omni._worker_cpu_slots('CPU', omni._AVX2_NATIVE)


@pytest.fixture
def inventory(tmp_path, monkeypatch):
    root = tmp_path / 'local'
    root.mkdir()
    interpreter = root / 'python.exe'
    interpreter.write_bytes(b'local interpreter')
    hashes = {}
    for name in omni._ASSETS:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (b'language_id\tlanguage_name\nen\tEnglish\nuk\tUkrainian\n'
                if name == omni._CATALOG else name.encode('utf-8'))
        path.write_bytes(data)
        hashes[name] = sha256(data).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', hashes)
    monkeypatch.setattr(omni, '_interpreter', lambda root: interpreter)
    native = root / omni._AVX2_NATIVE
    native.mkdir(parents=True)
    dll, observer = native / 'libomnivoice.dll', native / 'capability.exe'
    dll.write_bytes(b'optimized DLL fixture')
    observer.write_bytes(b'baseline observer fixture')
    monkeypatch.setattr(omni, '_AVX2_DLL_SHA256', sha256(dll.read_bytes()).hexdigest())
    monkeypatch.setattr(omni, '_AVX2_OBSERVER_SHA256', sha256(observer.read_bytes()).hexdigest())
    _, assets = omni._runtime_spec('CPU', root=root)
    return root, native, omni.digest(assets)


def test_inventory_checks_executable_as_well_as_dll(inventory):
    root, _, identity = inventory
    with omni._runtime(root, lambda: False, device='CPU', runtime_sha=identity) as admitted:
        assert admitted[-1] == {'en', 'uk'}


@pytest.mark.parametrize('change', ['dll', 'observer', 'missing-observer', 'extra-dll'])
def test_optimized_inventory_mutations_do_not_fall_back(inventory, change):
    root, native, identity = inventory
    if change == 'extra-dll':
        (native / 'extra.DLL').write_bytes(b'extra')
    elif change == 'missing-observer':
        (native / 'capability.exe').unlink()
    else:
        path = native / ('libomnivoice.dll' if change == 'dll' else 'capability.exe')
        data = path.read_bytes()
        path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    with pytest.raises((ModelManifestError, OSError, ValueError)):
        with omni._runtime(root, lambda: False, device='CPU', runtime_sha=identity):
            pytest.fail('A changed optimized runtime must not be admitted')


@pytest.fixture
def guard():
    # Execute the exact worker definitions, not a second implementation.
    tree = ast.parse(omni._WORKER)
    names = {'REQUIRED_LEAF1', 'REQUIRED_LEAF7', 'AVX2_OBSERVER_SHA256'}
    functions = {'require', 'validate_capabilities', '_avx2_affinity', '_avx2_pairs', '_avx2_guard'}
    nodes = [node for node in tree.body if
             (isinstance(node, ast.FunctionDef) and node.name in functions) or
             (isinstance(node, ast.Assign) and len(node.targets) == 1
              and isinstance(node.targets[0], ast.Name) and node.targets[0].id in names)]
    assert len(nodes) == len(names) + len(functions)
    namespace = {'Path': Path, 'sha256': sha256}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<actual-optimized-worker>', 'exec'), namespace)
    return namespace


def receipt(guard):
    return {'schema': 1, 'kind': 'windows-avx2-os-state', 'pid': 42, 'processor_group': 0,
            'process_mask': 3, 'system_mask': 15, 'process_mask_after': 3,
            'system_mask_after': 15, 'thread_mask_before': 3, 'thread_mask_after': 3,
            'processors': [{'bit': bit, 'maximum_leaf': 13,
                            'leaf1_ecx': guard['REQUIRED_LEAF1'], 'leaf7_ebx': guard['REQUIRED_LEAF7'],
                            'xgetbv_called': True, 'xcr0': 7} for bit in (0, 1)]}


def test_exact_two_processor_receipt(guard):
    value = receipt(guard)
    assert guard['validate_capabilities'](value, expected_process_mask=3) is value


@pytest.mark.parametrize('field,value', [
    ('schema', True), ('pid', 0), ('processor_group', 64), ('process_mask', 1),
    ('system_mask_after', 7), ('thread_mask_after', 1), ('processors', []),
])
def test_bad_capability_top_level(guard, field, value):
    row = receipt(guard)
    row[field] = value
    with pytest.raises(ValueError):
        guard['validate_capabilities'](row, expected_process_mask=3)


@pytest.mark.parametrize('field,value', [
    ('bit', 0), ('maximum_leaf', 6), ('leaf1_ecx', 0), ('leaf7_ebx', 0),
    ('xgetbv_called', 1), ('xcr0', 2), ('xcr0', True),
])
def test_each_allowed_core_must_pass(guard, field, value):
    row = receipt(guard)
    row['processors'][1][field] = value
    with pytest.raises(ValueError):
        guard['validate_capabilities'](row, expected_process_mask=3)


def test_duplicate_capability_key_is_refused(guard):
    with pytest.raises(ValueError, match='Duplicate'):
        json.loads('{"pid":1,"pid":2}', object_pairs_hook=guard['_avx2_pairs'])


@pytest.mark.parametrize('mode', ['success', 'wrong-group', 'wrong-system', 'changed-mask',
                                  'bad-exit', 'stderr', 'duplicate', 'oversize', 'changed-binary'])
def test_guard_runs_only_exact_observer_and_checks_same_worker_affinity(guard, tmp_path, monkeypatch, mode):
    native = tmp_path / 'OmniVoiceCPUAVX2'
    native.mkdir()
    observer = native / 'capability.exe'
    observer.write_bytes(b'x' * 23040)
    guard['AVX2_OBSERVER_SHA256'] = sha256(observer.read_bytes()).hexdigest()
    if mode == 'changed-binary':
        observer.write_bytes(b'y' * 23040)
    seen = []
    states = iter([(3, 15, 0), (1, 15, 0) if mode == 'changed-mask' else (3, 15, 0)])
    guard['_avx2_affinity'] = lambda *args: next(states)
    value = receipt(guard)
    if mode == 'wrong-group':
        value['processor_group'] = 1
    if mode == 'wrong-system':
        value['system_mask'] = value['system_mask_after'] = 7
    raw = json.dumps(value).encode()
    if mode == 'duplicate':
        raw = raw[:-1] + b', "pid": 42}'
    if mode == 'oversize':
        raw += b' ' * 32768

    def fake_run(argv, **kwargs):
        seen.append((argv, kwargs))
        return SimpleNamespace(returncode=1 if mode == 'bad-exit' else 0,
                               stderr=b'error' if mode == 'stderr' else b'', stdout=raw)
    monkeypatch.setattr(subprocess, 'run', fake_run)
    if mode == 'success':
        assert guard['_avx2_guard'](native, None, None, 3) == (3, 15, 0)
    else:
        with pytest.raises(ValueError):
            guard['_avx2_guard'](native, None, None, 3)
    if mode == 'changed-binary':
        assert not seen
    else:
        assert len(seen) == 1
        argv, kwargs = seen[0]
        assert argv == [str(observer)]
        assert kwargs['shell'] is False and kwargs['timeout'] == 15
        assert kwargs['stdin'] == subprocess.DEVNULL


def test_actual_worker_refuses_optimized_pack_before_loader_without_observer(tmp_path):
    native = tmp_path / 'OmniVoiceCPUAVX2'
    native.mkdir()
    sentinel = tmp_path / 'loader-executed'
    script = tmp_path / 'loader.py'
    script.write_text('from pathlib import Path\nPath(' + repr(str(sentinel)) +
                      ').write_text("unexpected")\n', encoding='utf-8')
    result = subprocess.run([sys.executable, '-I', '-B', '-c', omni._WORKER,
                             str(script), sha256(script.read_bytes()).hexdigest(),
                             str(tmp_path), str(native), 'CPU', 'en', '1',
                             str(tmp_path / 'output.wav')],
                            input=b'fixture', capture_output=True, timeout=30,
                            cwd=tmp_path, env=omni._worker_environment(tmp_path))
    assert result.returncode != 0
    assert not sentinel.exists() and not (tmp_path / 'output.wav').exists()


@pytest.mark.parametrize('native,optimized,expected_limit,expected_steps', [
    (omni._NATIVE, False, 400, 8),
    (omni._CPU_NATIVE, False, 400, 8),
    (omni._AVX2_NATIVE, True, 200, 16),
], ids=['vulkan', 'cpu', 'avx2'])
def test_pack_policy_matches_exact_embedded_worker(native, optimized, expected_limit, expected_steps):
    tree = ast.parse(omni._WORKER)
    limit = next(node for node in tree.body if isinstance(node, ast.Assign)
                 and isinstance(node.targets[0], ast.Name)
                 and node.targets[0].id == 'segment_limit')
    synth = next(node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute) and node.func.attr == 'synthesize')
    steps = next(kw.value for kw in synth.keywords if kw.arg == 'steps')
    scope = {'optimized': optimized}
    exec(compile(ast.Module(body=[limit], type_ignores=[]), '<worker policy>', 'exec'), scope)
    actual_steps = eval(compile(ast.Expression(steps), '<worker steps>', 'eval'), scope)
    assert omni._synthesis_policy(native) == (expected_limit, expected_steps)
    assert (scope['segment_limit'], actual_steps) == (expected_limit, expected_steps)


def test_registered_avx2_policy_preserves_deadline_and_separates_old_cache(inventory, tmp_path, monkeypatch):
    import wave
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

    root, _, _ = inventory
    private = tmp_path / 'library'
    private.mkdir()
    wav = tmp_path / 'source.wav'

    def write_wave(path):
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x11\x12' * 72000)

    write_wave(wav)
    manifest = omni.prepare_profile(wav, 'Synthetic authorized reference.', root,
        tmp_path / 'profile', name='Synthetic AVX2', languages=('en', 'uk'),
        device='CPU', authorized=True)
    profile = EngineProfileStore(private).register(manifest)
    registry = configured_voice_registry(private)
    voice = 'local-' + profile.id + ':voice'
    identity = registry.cache_identity(voice)
    assert identity['adapter'] == 'kx47-omnivoice-8-avx2-quality'
    for revision in (5, 6, 7):
        prior = {**identity, 'adapter': f'kx47-omnivoice-{revision}-avx2-quality'}
        assert omni.digest(identity) != omni.digest(prior)
    assert (identity['synthesis_steps'], identity['segment_limit']) == (16, 200)
    legacy = {key: value for key, value in identity.items()
              if key not in ('synthesis_steps', 'segment_limit')}
    legacy['adapter'] = 'kx47-omnivoice-4'
    assert omni.digest(identity) != omni.digest(legacy)
    assert registry.segment_limit(voice) == 200
    assert configured_voice_registry(private).cache_identity(voice) == identity
    calls = []

    def worker(command, *, data, output, timeout, **kwargs):
        calls.append((data.decode('utf-8'), timeout))
        assert command[4] == omni._WORKER
        write_wave(output)

    monkeypatch.setattr(omni, '_run', worker)
    output = tmp_path / 'accepted.wav'
    registry.synthesize('𐀀' * 200, output, voice=voice, language='uk')
    assert output.exists() and calls == [('𐀀' * 200, 600)]
    rejected = tmp_path / 'rejected.wav'
    with pytest.raises(ValueError, match='200'):
        registry.synthesize('𐀀' * 201, rejected, voice=voice, language='uk')
    assert not rejected.exists() and len(calls) == 1
