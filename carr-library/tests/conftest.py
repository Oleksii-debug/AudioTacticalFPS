"""Run qualification children against the packages selected by pytest."""
import os
from pathlib import Path

import pytest


@pytest.fixture
def source_child_env():
    # pytest's pythonpath configuration changes the parent sys.path only.
    # Installed qualification also reads tests from the checkout, so its test
    # path cannot identify the application selected by the parent interpreter.
    import bootstrap
    import carr_library
    roots = (Path(carr_library.__file__).resolve().parent.parent,
             Path(bootstrap.__file__).resolve().parent.parent)
    environment = dict(os.environ)
    environment['PYTHONPATH'] = os.pathsep.join(dict.fromkeys(map(str, roots)))
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    # A -c/-m child otherwise searches its working directory before PYTHONPATH.
    environment['PYTHONSAFEPATH'] = '1'
    return environment


@pytest.fixture
def source_child_path(monkeypatch, source_child_env):
    """For CLI helpers that deliberately construct a subprocess environment."""
    monkeypatch.setenv('PYTHONPATH', source_child_env['PYTHONPATH'])
    monkeypatch.setenv('PYTHONDONTWRITEBYTECODE', '1')
    monkeypatch.setenv('PYTHONSAFEPATH', source_child_env['PYTHONSAFEPATH'])
