"""Exercise every OmniVoice runtime pin without loading DLLs or model weights."""
from hashlib import sha256
from types import SimpleNamespace

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.model_manifest import ModelManifestError


COMPONENTS = tuple(omni._ASSETS)


@pytest.fixture
def runtime_inventory(tmp_path, monkeypatch):
    root = tmp_path / 'KX-47 контроль'
    root.mkdir()
    interpreter = root / 'python.exe'
    interpreter.write_bytes(b'local interpreter fixture')
    expected = {}
    for component in COMPONENTS:
        path = root / component
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = (b'language_id\tlanguage_name\nja\tJapanese\npl\tPolish\n'
                   if component == omni._CATALOG else component.encode('utf-8'))
        path.write_bytes(payload)
        expected[component] = sha256(payload).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', expected)
    monkeypatch.setattr(omni, '_interpreter', lambda root: interpreter)
    return root, sha256(interpreter.read_bytes()).hexdigest()


def test_exact_inventory_admits_both_declared_languages(runtime_inventory):
    root, interpreter_sha = runtime_inventory
    with omni._runtime(root, lambda: False, interpreter_sha=interpreter_sha) as admitted:
        assert admitted == (root.resolve(), root / 'python.exe', interpreter_sha, {'ja', 'pl'})


@pytest.mark.parametrize('component', COMPONENTS, ids=lambda name: name.rsplit('/', 1)[-1])
def test_each_runtime_pin_rejects_same_size_mutation(runtime_inventory, component):
    root, interpreter_sha = runtime_inventory
    asset = root / component
    original = asset.read_bytes()
    asset.write_bytes(bytes([original[0] ^ 1]) + original[1:])
    assert len(asset.read_bytes()) == len(original)
    with pytest.raises(ModelManifestError, match='file changed'):
        with omni._runtime(root, lambda: False, interpreter_sha=interpreter_sha):
            pytest.fail('A modified runtime asset must not be admitted')


@pytest.mark.parametrize('component', COMPONENTS, ids=lambda name: name.rsplit('/', 1)[-1])
def test_each_runtime_pin_rejects_missing_component(runtime_inventory, component):
    root, interpreter_sha = runtime_inventory
    (root / component).unlink()
    with pytest.raises((FileNotFoundError, ModelManifestError)):
        with omni._runtime(root, lambda: False, interpreter_sha=interpreter_sha):
            pytest.fail('An incomplete runtime must not be admitted')


def test_changed_interpreter_does_not_admit_runtime(runtime_inventory):
    root, interpreter_sha = runtime_inventory
    interpreter = root / 'python.exe'
    original = interpreter.read_bytes()
    interpreter.write_bytes(bytes([original[0] ^ 1]) + original[1:])
    with pytest.raises(ModelManifestError, match='Python executable changed'):
        with omni._runtime(root, lambda: False, interpreter_sha=interpreter_sha):
            pytest.fail('A changed interpreter must not be admitted')


def test_cancelled_inventory_does_not_yield(runtime_inventory):
    root, interpreter_sha = runtime_inventory
    with pytest.raises(InterruptedError):
        with omni._runtime(root, lambda: True, interpreter_sha=interpreter_sha):
            pytest.fail('A cancelled runtime verification must not be admitted')


@pytest.mark.parametrize('change', ['unexpected', 'missing'])
def test_windows_inventory_rejects_noncanonical_dll_set(runtime_inventory, monkeypatch, change):
    root, interpreter_sha = runtime_inventory
    # Select only the adapter's Windows inventory branch; leave pathlib and the
    # actual host filesystem helpers unchanged. This is not a native DLL test.
    monkeypatch.setattr(omni, 'os', SimpleNamespace(name='nt'))
    native = root / omni._NATIVE
    if change == 'unexpected':
        (native / 'unexpected.dll').write_bytes(b'unreviewed')
    else:
        (native / 'libunwind.dll').unlink()
    with pytest.raises(ModelManifestError, match='DLL set differs'):
        with omni._runtime(root, lambda: False, interpreter_sha=interpreter_sha):
            pytest.fail('An unexpected DLL inventory must not be admitted')


@pytest.fixture
def cpu_inventory(runtime_inventory, monkeypatch):
    root, interpreter_sha = runtime_inventory
    native = root / omni._CPU_NATIVE
    native.mkdir(parents=True)
    dll = native / 'libomnivoice.dll'
    dll.write_bytes(b'CPU-only fixture')
    monkeypatch.setattr(omni, '_CPU_DLL_SHA256', sha256(dll.read_bytes()).hexdigest())
    name, assets = omni._runtime_spec('CPU', root=root)
    assert name == omni._CPU_NATIVE
    return root, interpreter_sha, assets


def test_separate_cpu_pack_preserves_all_non_native_pins(cpu_inventory):
    root, interpreter_sha, assets = cpu_inventory
    assert len(assets) == 5
    assert {k: v for k, v in assets.items() if not k.startswith(omni._CPU_NATIVE + '/')} == {
        k: v for k, v in omni._ASSETS.items() if not k.startswith(omni._NATIVE + '/')}
    assert omni.digest(assets) != omni.digest(omni._ASSETS)
    with omni._runtime(root, lambda: False, interpreter_sha=interpreter_sha,
                       device='CPU', runtime_sha=omni.digest(assets)) as admitted:
        assert admitted[-1] == {'ja', 'pl'}


@pytest.mark.parametrize('device', ['CPU', 'Vulkan0', 'Vulkan12'])
def test_legacy_pin_never_switches(cpu_inventory, device):
    root, interpreter_sha, _ = cpu_inventory
    assert omni._runtime_spec(device, root=root, runtime_sha=omni.digest(omni._ASSETS)) == (
        omni._NATIVE, omni._ASSETS)
    with omni._runtime(root, lambda: False, interpreter_sha=interpreter_sha,
                       device=device, runtime_sha=omni.digest(omni._ASSETS)):
        pass


@pytest.mark.parametrize('device', ['Vulkan0', 'Vulkan12', None])
def test_cpu_pin_cannot_admit_vulkan(cpu_inventory, device):
    root, _, assets = cpu_inventory
    with pytest.raises(ModelManifestError, match='not reviewed'):
        omni._runtime_spec(device, runtime_sha=omni.digest(assets))
    assert omni._runtime_spec(device, root=root) == (omni._NATIVE, omni._ASSETS)


@pytest.mark.parametrize('pin', ['', '0' * 64, 'f' * 64, 42])
def test_unknown_pack_pin(pin):
    with pytest.raises(ModelManifestError, match='not reviewed'):
        omni._runtime_spec('CPU', runtime_sha=pin)


@pytest.mark.parametrize('change', ['missing', 'changed', 'extra', 'extra-uppercase'])
def test_cpu_inventory_fails_closed(cpu_inventory, change):
    root, interpreter_sha, assets = cpu_inventory
    native = root / omni._CPU_NATIVE
    dll = native / 'libomnivoice.dll'
    if change == 'missing':
        dll.unlink()
    elif change == 'changed':
        dll.write_bytes(b'CPU-only fixturE')
    else:
        (native / ('extra.DLL' if change == 'extra-uppercase' else 'extra.dll')).write_bytes(b'extra')
    with pytest.raises(ModelManifestError):
        with omni._runtime(root, lambda: False, interpreter_sha=interpreter_sha,
                           device='CPU', runtime_sha=omni.digest(assets)):
            pytest.fail('A bad CPU pack cannot fall back to the legacy DLL')


def test_cpu_pin_is_not_replaced_if_directory_disappears(cpu_inventory):
    root, _, assets = cpu_inventory
    directory = root / omni._CPU_NATIVE
    (directory / 'libomnivoice.dll').unlink()
    directory.rmdir()
    assert omni._runtime_spec('CPU', runtime_sha=omni.digest(assets), root=root) == (
        omni._CPU_NATIVE, assets)
    with pytest.raises((OSError, ValueError, RuntimeError)):
        with omni._runtime(root, lambda: False, device='CPU', runtime_sha=omni.digest(assets)):
            pytest.fail('Missing CPU directory must not enable legacy fallback')


@pytest.mark.parametrize('phase', ['hash', 'catalog', 'body'])
def test_windows_inventory_rejects_late_extra_dll(runtime_inventory, monkeypatch, phase):
    root, interpreter_sha = runtime_inventory
    monkeypatch.setattr(omni, 'os', SimpleNamespace(name='nt'))
    extra = root / omni._NATIVE / 'unexpected.DLL'
    original_digest, original_catalog = omni.digest_file, omni._catalog

    def digest_file(path, **kwargs):
        result = original_digest(path, **kwargs)
        if phase == 'hash' and path.name == 'libomnivoice.dll':
            extra.write_bytes(b'unreviewed')
        return result

    def catalog(stream):
        result = original_catalog(stream)
        if phase == 'catalog':
            extra.write_bytes(b'unreviewed')
        return result

    monkeypatch.setattr(omni, 'digest_file', digest_file)
    monkeypatch.setattr(omni, '_catalog', catalog)
    entered = False
    with pytest.raises(ModelManifestError, match='DLL set differs'):
        with omni._runtime(root, lambda: False, interpreter_sha=interpreter_sha):
            entered = True
            if phase == 'body':
                extra.write_bytes(b'unreviewed')
    assert entered is (phase == 'body')


def test_cancel_after_catalog_does_not_admit_runtime(runtime_inventory, monkeypatch):
    root, interpreter_sha = runtime_inventory
    original_catalog = omni._catalog
    stopped = False

    def catalog(stream):
        nonlocal stopped
        codes = original_catalog(stream)
        stopped = True
        return codes

    monkeypatch.setattr(omni, '_catalog', catalog)
    with pytest.raises(InterruptedError):
        with omni._runtime(root, lambda: stopped, interpreter_sha=interpreter_sha):
            pytest.fail('A late-cancelled runtime must not yield')
