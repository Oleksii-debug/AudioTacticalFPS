"""The native effects probe must qualify the explicitly selected implementation."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_audio_effects_smoke.py'


@pytest.fixture
def probe():
    spec = importlib.util.spec_from_file_location('native_effects_probe', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def module_file(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('# synthetic implementation origin\n', encoding='utf-8')
    return SimpleNamespace(__file__=str(path))


def test_source_mode_accepts_actual_imports_and_default_rejects_checkout(probe):
    from carr_library.audio import models
    from carr_library.reader import narration_text
    from carr_library.research import export_file
    from carr_library.ui import audio_effects, audio_studio

    assert models and narration_text and export_file and audio_effects and audio_studio
    for name in ('carr_library.reader', 'carr_library.research'):
        namespace = sys.modules[name]
        assert namespace.__file__ is None
        assert namespace.__spec__.submodule_search_locations
    assert probe.verify_implementation_origin(source=True)
    with pytest.raises(AssertionError, match='outside the expected installed package'):
        probe.verify_implementation_origin()


@pytest.mark.parametrize('foreign', ['installed', 'sibling', 'traversal'])
def test_source_mode_rejects_one_mixed_module(tmp_path, monkeypatch, probe, foreign):
    checkout = tmp_path / 'checkout'
    source = checkout / 'src/carr_library'
    monkeypatch.setattr(probe, '__file__', str(checkout / 'scripts/probe.py'))
    if foreign == 'installed':
        outside = tmp_path / 'site-packages/carr_library/late.py'
    elif foreign == 'sibling':
        outside = checkout / 'src/carr_library_other/late.py'
    else:
        outside = source / '../../outside/late.py'
    modules = {
        'carr_library': module_file(source / '__init__.py'),
        'carr_library.ui.audio_effects': module_file(source / 'ui/audio_effects.py'),
        'carr_library.late': module_file(outside),
    }
    monkeypatch.setattr(probe, 'sys', SimpleNamespace(modules=modules))
    with pytest.raises(AssertionError, match='carr_library.late.*outside the expected source checkout'):
        probe.verify_implementation_origin(source=True)


def test_installed_default_requires_the_interpreters_package_root(tmp_path, monkeypatch, probe):
    installed = tmp_path / 'environment/Lib/site-packages'
    monkeypatch.setattr(probe, 'sysconfig', SimpleNamespace(get_path=lambda kind: str(installed)))
    modules = {'carr_library': module_file(installed / 'carr_library/__init__.py')}
    monkeypatch.setattr(probe, 'sys', SimpleNamespace(modules=modules))
    assert probe.verify_implementation_origin()
    modules['carr_library.late'] = module_file(tmp_path / 'other/site-packages/carr_library/late.py')
    with pytest.raises(AssertionError, match='carr_library.late.*outside the expected installed package'):
        probe.verify_implementation_origin()


@pytest.mark.parametrize('source', [False, True])
def test_missing_ordinary_implementation_file_is_rejected(monkeypatch, probe, source):
    monkeypatch.setattr(probe, 'sys', SimpleNamespace(modules={'carr_library': SimpleNamespace()}))
    with pytest.raises(AssertionError, match='no verifiable implementation file'):
        probe.verify_implementation_origin(source=source)


@pytest.mark.parametrize('source', [False, True])
@pytest.mark.parametrize('mutation', [
    None, 'foreign_path', 'foreign_spec', 'empty_path', 'empty_spec',
    'missing_path', 'missing_spec', 'file_path', 'missing_directory',
])
def test_namespace_origin_requires_complete_local_directories(tmp_path, monkeypatch, probe, source, mutation):
    checkout = tmp_path / 'checkout'
    installed = tmp_path / 'environment/Lib/site-packages'
    monkeypatch.setattr(probe, '__file__', str(checkout / 'scripts/probe.py'))
    monkeypatch.setattr(probe, 'sysconfig', SimpleNamespace(get_path=lambda kind: str(installed)))
    root = (checkout / 'src' if source else installed) / 'carr_library'
    directory = root / 'reader'
    directory.mkdir(parents=True)
    namespace = SimpleNamespace(__file__=None, __path__=[str(directory)],
        __spec__=SimpleNamespace(origin=None, submodule_search_locations=[str(directory)]))
    if mutation in ('foreign_path', 'foreign_spec'):
        foreign = tmp_path / 'other/carr_library/reader'
        foreign.mkdir(parents=True)
        if mutation == 'foreign_path':
            namespace.__path__.append(str(foreign))
        else:
            namespace.__spec__.submodule_search_locations.append(str(foreign))
    elif mutation == 'empty_path':
        namespace.__path__ = []
    elif mutation == 'empty_spec':
        namespace.__spec__.submodule_search_locations = []
    elif mutation == 'missing_path':
        del namespace.__path__
    elif mutation == 'missing_spec':
        namespace.__spec__.submodule_search_locations = None
    elif mutation == 'file_path':
        namespace.__path__ = [module_file(directory / 'file.py').__file__]
    elif mutation == 'missing_directory':
        namespace.__path__ = [str(directory / 'missing')]
    monkeypatch.setattr(probe, 'sys', SimpleNamespace(modules={'carr_library.reader': namespace}))
    if mutation is None:
        assert probe.verify_implementation_origin(source=source)
    else:
        with pytest.raises(AssertionError, match='carr_library.reader'):
            probe.verify_implementation_origin(source=source)


@pytest.mark.parametrize('source', [False, True])
def test_cli_source_mode_is_explicit(monkeypatch, probe, source):
    calls = []
    monkeypatch.setattr(sys, 'argv', [str(SCRIPT), '--native', *(['--source'] if source else [])])
    monkeypatch.setattr(probe, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(probe, 'run_native', lambda **options: calls.append(options) or 0)
    assert probe.main() == 0
    assert calls == [{'source_checkout': source}]
