"""Bind the owner semantic probe to the existing installed-source admission.

These are synthetic source/metadata fixtures; no Windows installation or model
inference is represented by these portable regressions.
"""
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def admission(tmp_path, monkeypatch):
    script = ROOT / 'scripts/windows_owner_semantic_smoke.py'
    spec = importlib.util.spec_from_file_location('owner_semantic_admission_test', script)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    checkout = tmp_path / 'selected checkout Ω'
    for relative in ('scripts/windows_installed_desktop_smoke.py',
                     'scripts/windows_automatic_ocr_smoke.py', 'packaging/install_windows.py'):
        target = checkout / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / relative).read_bytes())
    bundle = tmp_path / 'installed application Ω' / 'bundle'
    package = bundle / '.venv/Lib/site-packages/carr_library'
    modules = {}
    for relative, name in (('__init__.py', 'carr_library'), ('semantic.py', 'carr_library.semantic')):
        raw = ('# synthetic ' + name + '\n').encode()
        for parent in (package, checkout / 'src/carr_library'):
            path = parent / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        modules[name] = SimpleNamespace(__file__=str(package / relative))
    modules['carr_library'].__path__ = [str(package)]
    interpreter = bundle / '.venv/Scripts/python.exe'
    interpreter.parent.mkdir(parents=True)
    interpreter.write_bytes(b'Synthetic interpreter path; never executed.')
    marker = bundle / '.venv/.installation-complete'
    marker.write_bytes(b'synthetic completed fixture')
    for command in (['git', 'init', '--quiet'], ['git', 'add', '.'],
                    ['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                     'commit', '--quiet', '-m', 'Synthetic selected source']):
        subprocess.run(command, cwd=checkout, check=True, capture_output=True)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=checkout, text=True).strip()
    manifest = bundle / 'bundle-manifest.json'
    manifest.write_text(json.dumps({'schema': 1, 'source_commit': commit,
                                   'files': {'fixture.txt': '0' * 64}}), encoding='utf-8')
    metadata = package.parent / 'universal_research_library-0.0.dist-info'
    metadata.mkdir()
    (metadata / 'METADATA').write_text(
        'Metadata-Version: 2.1\nName: universal-research-library\nVersion: 0.0\n', encoding='utf-8')
    (metadata / 'RECORD').write_text('carr_library/__init__.py,,\n', encoding='utf-8')
    state = SimpleNamespace(probe=probe, checkout=checkout, bundle=bundle, package=package,
                            modules=modules, marker=marker, manifest=manifest, commit=commit,
                            distributions=list(importlib.metadata.distributions(path=[str(package.parent)])),
                            runtime=SimpleNamespace(executable=str(interpreter),
                                flags=SimpleNamespace(isolated=True), dont_write_bytecode=True,
                                modules=modules), loaded=[])
    real_run_path = runpy.run_path

    def load(path):
        # Execute the real retained helpers; only the claimed interpreter and
        # loaded synthetic-module view are controlled, never their admission.
        values = real_run_path(path)
        state.loaded.append(Path(path).name)
        if Path(path).name == 'windows_installed_desktop_smoke.py':
            values['admit'].__globals__['sys'] = state.runtime
        return values

    monkeypatch.setattr(probe.runpy, 'run_path', load)
    monkeypatch.setattr(probe.importlib.metadata, 'distributions', lambda: state.distributions)
    monkeypatch.setattr(probe, 'sys', state.runtime)
    monkeypatch.setitem(sys.modules, 'carr_library', modules['carr_library'])
    return state


def test_actual_retained_helpers_admit_one_wheel_and_source_bound_manifest(admission):
    a = admission
    assert not (a.checkout / 'scripts/installed_qualification.py').exists()
    package, binding = a.probe.admit_installed(a.bundle, a.commit, a.checkout)
    assert package == a.package
    assert binding == {'manifest_sha256': hashlib.sha256(a.manifest.read_bytes()).hexdigest()}
    assert a.loaded == ['windows_installed_desktop_smoke.py', 'windows_automatic_ocr_smoke.py']
    hashes = a.probe.installed_modules(package, a.checkout, required=('carr_library.semantic',))
    assert hashes == {name: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
                      for name, module in a.modules.items()}


@pytest.mark.parametrize('change, message', [
    ('wrong-interpreter', 'installed interpreter'),
    ('not-isolated', 'Run the probe with -I -B'),
    ('missing-marker', 'installation is incomplete'),
    ('wrong-source', 'source checkout differs'),
    ('wrong-manifest', 'bundle belongs to another'),
    ('no-record', 'Exactly one installed wheel record'),
    ('duplicate-record', 'Exactly one installed wheel record'),
    ('checkout-package', 'imported the checkout package'),
])
def test_existing_installation_and_wheel_refusals_remain(admission, change, message):
    a = admission
    commit = a.commit
    if change == 'wrong-interpreter':
        a.runtime.executable = str(a.manifest)
    elif change == 'not-isolated':
        a.runtime.flags.isolated = False
    elif change == 'missing-marker':
        a.marker.unlink()
    elif change == 'wrong-source':
        commit = 'f' * 40
    elif change == 'wrong-manifest':
        value = json.loads(a.manifest.read_bytes())
        value['source_commit'] = 'f' * 40
        a.manifest.write_text(json.dumps(value), encoding='utf-8')
    elif change == 'no-record':
        a.distributions.clear()
    elif change == 'duplicate-record':
        a.distributions *= 2
    else:
        a.modules['carr_library'].__file__ = str(a.checkout / 'src/carr_library/__init__.py')
    with pytest.raises((AssertionError, RuntimeError), match=message):
        a.probe.admit_installed(a.bundle, commit, a.checkout)


def test_one_valid_record_for_a_foreign_installation_is_not_this_bundle(admission):
    a = admission
    foreign = a.bundle.parent / 'other environment/Lib/site-packages'
    package = foreign / 'carr_library'
    metadata = foreign / 'universal_research_library-0.0.dist-info'
    package.mkdir(parents=True)
    metadata.mkdir()
    (package / '__init__.py').write_bytes((a.package / '__init__.py').read_bytes())
    (metadata / 'RECORD').write_text('carr_library/__init__.py,,\n', encoding='utf-8')
    a.distributions[:] = [importlib.metadata.PathDistribution(metadata)]
    a.modules['carr_library'].__file__ = str(package / '__init__.py')
    with pytest.raises(AssertionError, match='wheel must belong to this installed bundle'):
        a.probe.admit_installed(a.bundle, a.commit, a.checkout)


@pytest.mark.parametrize('change, message', [
    ('changed-bytes', 'differs from the candidate'),
    ('foreign-origin', 'outside the installed wheel'),
    ('missing-required', 'Required installed module was not executed'),
    ('foreign-namespace', 'Namespace package is outside'),
])
def test_semantic_origin_checks_reject_mixed_or_changed_modules(admission, change, message):
    a = admission
    before = a.probe.installed_modules(a.package, a.checkout, required=('carr_library.semantic',))
    assert set(before) == {'carr_library', 'carr_library.semantic'}
    if change == 'changed-bytes':
        (a.package / 'semantic.py').write_bytes(b'# changed after source admission\n')
    elif change == 'foreign-origin':
        a.modules['carr_library.semantic'].__file__ = str(a.checkout / 'src/carr_library/semantic.py')
    elif change == 'missing-required':
        del a.modules['carr_library.semantic']
    else:
        a.modules['carr_library.research'] = SimpleNamespace(
            __file__=None, __path__=[str(a.checkout / 'src/carr_library')])
    with pytest.raises(AssertionError, match=message):
        a.probe.installed_modules(a.package, a.checkout, required=('carr_library.semantic',))


def test_desktop_default_still_requires_its_original_gui_modules(admission):
    a = admission
    desktop = runpy.run_path(str(a.checkout / 'scripts/windows_installed_desktop_smoke.py'))
    with pytest.raises(AssertionError, match='Required installed module was not executed: carr_library.__main__'):
        desktop['installed_origins'](a.package, {})
