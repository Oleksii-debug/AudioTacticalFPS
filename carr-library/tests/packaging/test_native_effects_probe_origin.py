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
    from carr_library.ui import audio_effects

    assert models and audio_effects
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


def test_source_mode_rejects_missing_implementation_file(monkeypatch, probe):
    monkeypatch.setattr(probe, 'sys', SimpleNamespace(modules={'carr_library': SimpleNamespace()}))
    with pytest.raises(AssertionError, match='no verifiable implementation file'):
        probe.verify_implementation_origin(source=True)


@pytest.mark.parametrize('source', [False, True])
def test_cli_source_mode_is_explicit(monkeypatch, probe, source):
    calls = []
    monkeypatch.setattr(sys, 'argv', [str(SCRIPT), '--native', *(['--source'] if source else [])])
    monkeypatch.setattr(probe, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(probe, 'run_native', lambda **options: calls.append(options) or 0)
    assert probe.main() == 0
    assert calls == [{'source_checkout': source}]
