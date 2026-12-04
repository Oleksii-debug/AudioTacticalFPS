"""Admission checks for the native academic probe; no native PASS is inferred."""
import importlib.util
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('academic_migration_native_probe',
    ROOT / 'scripts/windows_managed_academic_migration_smoke.py')
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


@pytest.mark.parametrize('platform,isolated,source', (
    ('posix', True, native.SOURCE_A),
    ('nt', False, native.SOURCE_A),
    ('nt', True, '0' * 40),
))
def test_unavailable_or_unreviewed_native_host_refuses_before_loading(tmp_path, monkeypatch,
                                                                    platform, isolated, source):
    # These are source admission values, never a substitute Windows runtime.
    monkeypatch.setattr(native, 'os', SimpleNamespace(name=platform))
    monkeypatch.setattr(native, 'sys', SimpleNamespace(flags=SimpleNamespace(isolated=isolated)))
    monkeypatch.setattr(native, '_load', lambda *args: pytest.fail('Refused input loaded a native helper.'))
    with pytest.raises(RuntimeError, match='isolated Windows host'):
        native.probe(None, None, None, source, '1' * 40, None,
                     tmp_path / 'work', tmp_path / 'report')
    assert not tuple(tmp_path.iterdir())


def test_read_only_native_schema_observation_cannot_create_missing_data(tmp_path):
    database = tmp_path / 'absent.sqlite'
    with pytest.raises(sqlite3.OperationalError):
        native._schema(database)
    assert not database.exists()


def test_installed_child_is_complete_python_before_any_native_launch():
    compile(native.INSTALLED_DATA, 'owned-installed-academic-data', 'exec')
