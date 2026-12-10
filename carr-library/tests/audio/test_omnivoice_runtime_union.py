"""Synthetic merged runtime routes, with real enrollment and native reservations.

Only executable/model pins and the owned process are fixture substitutes. The
actual file inventory, profile admission, registry, resource broker, output
publication, and exact worker route statements run. No native speech executes.
"""
import ast
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.operations.broker import ResourceBroker, current_cpu_allowance
from carr_library.operations.models import ResourceLimits, ResourceRequest
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry


def _wave(path, seconds=3):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x12' * 24000 * seconds)


def _write(root, contents):
    for name, raw in contents.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


@pytest.fixture
def runtimes(tmp_path, monkeypatch):
    toolkit, sealed = tmp_path / 'toolkit', tmp_path / 'sealed'
    contents = {name: (b'language_id\tname\nen\tEnglish\nuk\tUkrainian\n'
                      if name == omni._CATALOG else ('fixture ' + name).encode())
                for name in omni._ASSETS}
    monkeypatch.setattr(omni, '_ASSETS', {
        name: sha256(raw).hexdigest() for name, raw in contents.items()})
    _write(toolkit, contents)
    _write(toolkit, {'.venv-host/Scripts/python.exe': b'toolkit interpreter'})
    for native, name, pin, raw in (
            (omni._CPU_NATIVE, 'libomnivoice.dll', '_CPU_DLL_SHA256', b'baseline DLL'),
            (omni._AVX2_NATIVE, 'libomnivoice.dll', '_AVX2_DLL_SHA256', b'optimized DLL'),
            (omni._AVX2_NATIVE, 'capability.exe', '_AVX2_OBSERVER_SHA256', b'observer')):
        _write(toolkit, {native + '/' + name: raw})
        monkeypatch.setattr(omni, pin, sha256(raw).hexdigest())
    sealed_contents = {name: raw for name, raw in contents.items()
                       if not name.startswith(omni._NATIVE + '/')}
    sealed_contents.update({cpu.PYTHON: b'sealed interpreter',
        cpu.NATIVE + '/libomnivoice.dll': b'sealed DLL',
        cpu.NATIVE + '/libc++.dll': b'sealed C++ dependency',
        cpu.NATIVE + '/libunwind.dll': b'sealed unwind dependency',
        'runtime/Lib/site-packages/reviewed.py': b'FIXTURE = True\n'})
    _write(sealed, sealed_contents)
    manifest = {'schema': 1, 'profile': 'omnivoice-cpu-avx2-fma-v1',
                'minimum_cpu': list(cpu.MINIMUM_CPU),
                'files': {name: {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
                          for name, raw in sealed_contents.items()}}
    raw = json.dumps(manifest, sort_keys=True).encode()
    (sealed / cpu.MANIFEST_NAME).write_bytes(raw)
    monkeypatch.setattr(cpu, 'MANIFEST_SHA256', sha256(raw).hexdigest())
    # Only the fixture manifest pin changes. The parent selects a worker
    # from the admitted runtime identity, even for matching folder names.
    _, baseline = omni._runtime_spec('CPU', root=toolkit)
    optimized = {name: pin for name, pin in baseline.items()
                 if not name.startswith(omni._CPU_NATIVE + '/')}
    optimized[omni._AVX2_NATIVE + '/libomnivoice.dll'] = omni._AVX2_DLL_SHA256
    optimized[omni._AVX2_NATIVE + '/capability.exe'] = omni._AVX2_OBSERVER_SHA256
    return {
        'sealed': (sealed, cpu.RUNTIME_ID, cpu.NATIVE, 'CPU'),
        'baseline': (toolkit, omni.digest(baseline), omni._CPU_NATIVE, 'CPU'),
        'optimized': (toolkit, omni.digest(optimized), omni._AVX2_NATIVE, 'CPU'),
        'vulkan': (toolkit, omni.digest(omni._ASSETS), omni._NATIVE, 'Vulkan0'),
    }


def _worker_route(command):
    """Execute the exact profile branch and observer call, without native APIs."""
    source = command[command.index('-c') + 1]
    portable = source == omni._PORTABLE_CPU_WORKER
    assert portable or source == omni._WORKER
    tree = ast.parse(source)
    if portable:
        # The sealed route has its own source and installs the offline policy
        # without entering the distinct toolkit's capability observer branch.
        start = next(index for index, node in enumerate(tree.body)
                     if isinstance(node, ast.Expr)
                     and ast.unparse(node) == 'sys.addaudithook(offline)')
    else:
        start = next(index for index, node in enumerate(tree.body)
                     if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                     and node.targets[0].id == 'optimized')
    end = next(index for index, node in enumerate(tree.body)
               if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id == 'raw')
    nodes = [node for node in tree.body[start:end]
             if not (isinstance(node, ast.If) and ast.unparse(node.test) == "sys.platform == 'win32'")]
    observed, audit = [], []

    def guard(native, kernel, process, mask):
        observed.append(native)
        return mask

    namespace = {'Path': Path,
        'device': command[-4], 'native': command[-5],
        'sys': SimpleNamespace(platform='win32', addaudithook=audit.append),
        'ctypes': SimpleNamespace(sizeof=lambda _: 8, c_void_p=object()),
        'offline': object(), '_avx2_guard': guard, 'kernel': object(),
        'process': object(), 'mask': 3}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<actual-worker-route>', 'exec'), namespace)
    assert audit == [namespace['offline']]
    return portable, namespace.get('optimized', False), observed


@pytest.mark.parametrize('route', ['sealed', 'baseline', 'optimized', 'vulkan'])
@pytest.mark.parametrize('slots', [1, 2])
def test_real_registration_and_reservation_keep_runtime_routes_separate(
        runtimes, tmp_path, monkeypatch, route, slots):
    root, runtime, native, device = runtimes[route]
    runtime_before = {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    actual_runtime = omni._runtime
    active = maximum = 0
    calls = []

    @contextmanager
    def retained(*args, **kwargs):
        nonlocal active, maximum
        assert active == 0, 'Complete runtime readers must never overlap.'
        assert Path(args[0]) == root
        assert kwargs['runtime'] == runtime and kwargs['device'] == device
        active += 1
        maximum = max(maximum, active)
        try:
            with actual_runtime(*args, **kwargs) as result:
                assert result[0] == root
                yield result
        finally:
            active -= 1

    def owned_run(command, **kwargs):
        assert active == 1
        calls.append((command, kwargs))
        source = command[command.index('-c') + 1]
        if source == cpu._CPU_PROBE:
            assert route == 'sealed'
            return json.dumps({'python': [3, 11, 18], 'numpy': '1.26.4',
                'features': dict.fromkeys(cpu.MINIMUM_CPU, True)}).encode()
        assert source == (omni._PORTABLE_CPU_WORKER if route == 'sealed' else omni._WORKER)
        assert command[1:command.index('-c')] == (['-I', '-B', '-X', 'utf8']
                                                  if route == 'sealed' else ['-I', '-B'])
        # Runtime authority comes from the admitted profile, never an ambient override.
        assert 'RESONANCE_OMNIVOICE_RUNTIME' not in kwargs['env']
        assert kwargs['env']['HF_HUB_OFFLINE'] == '1'
        assert current_cpu_allowance() == slots
        sealed, optimized, observations = _worker_route(command)
        assert sealed is (route == 'sealed')
        assert optimized is (route == 'optimized')
        assert observations == ([root / native] if route == 'optimized' else [])
        assert command[-5:-1] == [root / native, device, 'uk',
            '1' if route == 'sealed' else ('2' if route == 'vulkan' else str(slots))]
        script, expected = command[-8:-6]
        assert script == root / omni._SCRIPT and command[-6] == root / omni._MODELS
        assert sha256(Path(script).read_bytes()).hexdigest() == expected
        assert command[0] == root / (cpu.PYTHON if route == 'sealed'
                                     else '.venv-host/Scripts/python.exe')
        assert kwargs['data'] == 'Синтетичний маршрут.'.encode()
        _wave(kwargs['output'], 1)
        return b''

    monkeypatch.setattr(omni, '_runtime', retained)
    monkeypatch.setattr(omni, '_run', owned_run)
    reference = tmp_path / 'reference.wav'
    _wave(reference)
    manifest_path, receipt = omni.prepare_profile(reference, 'Exact fixture text.', root,
        tmp_path / 'voice', name='Same private profile', languages=('en', 'uk'),
        device=device, authorized=True, runtime_sha=runtime, return_manifest_sha=True)
    assert sha256(manifest_path.read_bytes()).hexdigest() == receipt
    manifest = LocalModelManifest.load(manifest_path, engine=omni.ENGINE)
    assert manifest.settings['runtime'] == runtime
    library = tmp_path / 'library'
    library.mkdir()
    profile = EngineProfileStore(library).register(manifest_path)
    registry = configured_voice_registry(library)
    voice = 'local-' + profile.id + ':voice'
    owner = ResourceBroker(tmp_path / 'resources', limits=ResourceLimits(cpu_slots=2))
    output = tmp_path / 'result.wav'
    with owner.reserve(ResourceRequest(cpu_slots=slots), operation_id='synthetic-route'):
        registry.synthesize('Синтетичний маршрут.', output, voice=voice, language='uk', volume=0.5)
    assert owner.snapshot()['leases'] == []
    assert maximum == 1 and active == 0 and output.is_file()
    identity = registry.cache_identity(voice)
    assert identity['manifest_sha256'] == receipt
    adapters = {'sealed': 'kx47-omnivoice-cpu-avx2-4',
                'optimized': 'kx47-omnivoice-7-avx2-quality'}
    assert identity['adapter'] == adapters.get(route, 'kx47-omnivoice-7')
    if route == 'optimized':
        assert (identity['synthesis_steps'], identity['segment_limit']) == (16, 200)
    else:
        assert 'synthesis_steps' not in identity and 'segment_limit' not in identity
    assert len(calls) == (3 if route == 'sealed' else 1)
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()} == runtime_before
    assert not list(tmp_path.glob('.omnivoice-*'))


@pytest.mark.parametrize('route', ['baseline', 'optimized', 'vulkan'])
def test_sealed_marker_never_accepts_a_toolkit_identity(runtimes, tmp_path, monkeypatch, route):
    root, _, _, _ = runtimes['sealed']
    monkeypatch.setattr(omni, '_run', lambda *a, **k: pytest.fail('A mismatched runtime must not execute.'))
    with pytest.raises(ModelManifestError,
                       match=r'^The prepared CPU runtime differs from the selected runtime identity\.$'):
        omni.prepare_profile(tmp_path / 'unused.wav', 'Exact text.', root, tmp_path / 'voice',
            name='Voice', languages=('uk',), device='CPU', authorized=True,
            runtime_sha=runtimes[route][1])
    assert not (tmp_path / 'voice').exists()


def test_two_runtime_argument_aliases_cannot_select_different_inventories(runtimes):
    root, sealed, _, _ = runtimes['sealed']
    with pytest.raises(ModelManifestError,
                       match=r'^The selected OmniVoice runtime identities disagree\.$'):
        with omni._runtime(root, lambda: False, runtime=sealed,
                           runtime_sha=runtimes['optimized'][1], device='CPU'):
            pytest.fail('Conflicting runtime pins must not select either inventory.')
