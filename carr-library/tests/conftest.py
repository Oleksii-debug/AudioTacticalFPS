"""Run source qualification children against the same checkout as pytest."""
import os
from pathlib import Path

import pytest


@pytest.fixture
def source_child_env():
    # pytest's pythonpath configuration changes the parent sys.path only.
    # Do not let an installed or unrelated checkout satisfy the crash probe.
    project = Path(__file__).resolve().parents[1]
    environment = dict(os.environ)
    environment['PYTHONPATH'] = os.pathsep.join((str(project / 'src'), str(project)))
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    return environment


@pytest.fixture
def source_child_path(monkeypatch, source_child_env):
    """For CLI helpers that deliberately construct a subprocess environment."""
    monkeypatch.setenv('PYTHONPATH', source_child_env['PYTHONPATH'])
    monkeypatch.setenv('PYTHONDONTWRITEBYTECODE', '1')
