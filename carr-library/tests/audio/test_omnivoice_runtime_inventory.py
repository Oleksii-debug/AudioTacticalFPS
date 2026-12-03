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
