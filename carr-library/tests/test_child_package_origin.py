"""Child probes must keep the actual parent origins in both package layouts."""
import json
from pathlib import Path
import subprocess
import sys

import pytest


CHILD = """
import bootstrap, carr_library, json
from pathlib import Path
print(json.dumps({name: str(Path(package.__file__).resolve())
                  for name, package in (('carr_library', carr_library),
                                        ('bootstrap', bootstrap))}))
"""

PARENT = r"""
import importlib.util, json, os, subprocess, sys
from pathlib import Path
import pytest

config = json.loads(sys.argv[1])
sys.path[:0] = config['roots']
import bootstrap, carr_library
selected = {name: str(Path(package.__file__).resolve())
            for name, package in (('carr_library', carr_library),
                                  ('bootstrap', bootstrap))}
assert selected == config['selected']
spec = importlib.util.spec_from_file_location('tested_child_fixtures', config['fixture'])
fixtures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixtures)

def child(environment=None):
    result = subprocess.run([sys.executable, '-B', '-c', config['child']],
        cwd=config['cwd'], env=environment, capture_output=True, text=True,
        encoding='utf-8', timeout=10)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)

# The unprotected control must really select the unrelated cwd/PYTHONPATH copy.
os.environ['PYTHONPATH'] = config['unrelated']
os.environ.pop('PYTHONSAFEPATH', None)
assert child() == config['unprotected']
environment = fixtures.source_child_env.__wrapped__()
assert environment['PYTHONPATH'].split(os.pathsep) == list(dict.fromkeys(config['roots']))
assert environment['PYTHONSAFEPATH'] == '1'
assert environment['PYTHONDONTWRITEBYTECODE'] == '1'
assert child(environment) == selected
with pytest.MonkeyPatch.context() as patch:
    fixtures.source_child_path.__wrapped__(patch, environment)
    assert child() == selected
assert child() == config['unprotected']
print(json.dumps({'selected': selected, 'protected': True}))
"""


def _package(root, name):
    package = root / name
    package.mkdir(parents=True, exist_ok=True)
    path = package / '__init__.py'
    path.write_text('"""Synthetic package origin probe."""\n', encoding='utf-8')
    return str(path.resolve())


@pytest.mark.parametrize('layout', ['shared', 'separate'])
@pytest.mark.parametrize('working_directory', ['neutral', 'shadow'])
def test_children_preserve_parent_package_origins(tmp_path, layout, working_directory):
    app_root = tmp_path / 'selected' / 'packages'
    bootstrap_root = app_root if layout == 'shared' else tmp_path / 'selected' / 'bootstrap-root'
    selected = {'carr_library': _package(app_root, 'carr_library'),
                'bootstrap': _package(bootstrap_root, 'bootstrap')}
    unrelated = tmp_path / 'unrelated'
    unprotected = {name: _package(unrelated, name) for name in selected}
    cwd = tmp_path / 'working-directory'
    cwd.mkdir()
    if working_directory == 'shadow':
        unprotected = {name: _package(cwd, name) for name in selected}
    config = {'roots': [str(app_root), str(bootstrap_root)], 'selected': selected,
              'unrelated': str(unrelated), 'unprotected': unprotected,
              'cwd': str(cwd), 'fixture': str(Path(__file__).with_name('conftest.py')),
              'child': CHILD}
    result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', PARENT,
                             json.dumps(config)], cwd=tmp_path, capture_output=True,
                            text=True, encoding='utf-8', timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {'selected': selected, 'protected': True}
