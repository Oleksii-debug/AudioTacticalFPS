"""Transport regressions; no simulated result counts as native UIA/MSAA."""
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
CLIENT = HERE / 'probe_catalog_quality_providers.py'
WRAPPER = """
import runpy, sys, types
comtypes = types.ModuleType('comtypes')
client = types.ModuleType('comtypes.client')
def unavailable(*args, **kwargs):
    raise RuntimeError('Недоступний інтерфейс')
client.GetModule = unavailable
comtypes.client = client
comtypes.GUID = object
sys.modules['comtypes'] = comtypes
sys.modules['comtypes.client'] = client
path = sys.argv[1]
sys.argv = [path, '--client', sys.argv[2]]
runpy.run_path(path, run_name='__main__')
"""


@pytest.mark.parametrize('encoding', ['cp1252', 'ascii', 'utf-8'])
@pytest.mark.parametrize('label', ['Citation style', 'Стиль цитування — 😀'])
def test_provider_client_wire_survives_redirected_stdout(encoding, label):
    targets = [{'hwnd': 1, 'control': label, 'value_pattern': 'multiline'}]
    proc = subprocess.run(
        [sys.executable, '-B', '-c', WRAPPER, str(CLIENT),
         json.dumps(targets, ensure_ascii=True)],
        env={**os.environ, 'PYTHONIOENCODING': encoding},
        capture_output=True, timeout=15, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.decode('utf-8'))
    assert result['rows'][0]['control'] == label
    for layer in ('uia', 'msaa'):
        assert result['rows'][0][layer]['result'] == 'ERROR'
        assert result['rows'][0][layer]['error'] == 'RuntimeError: Недоступний інтерфейс'
        assert result['initialization_errors'][layer] == 'RuntimeError: Недоступний інтерфейс'


def test_shared_parent_explicitly_requests_utf8(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'res13_matrix_encoding', HERE / 'probe_literature_matrix_providers.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, '__file__', str(tmp_path / 'parent.py'))
    monkeypatch.delenv('PYTHONIOENCODING', raising=False)
    monkeypatch.setenv('PYTHONUTF8', '0')
    (tmp_path / CLIENT.name).write_text(
        "import json, os, sys\n"
        "assert sys.flags.utf8_mode == 1\n"
        "print(json.dumps({'client_pid': os.getpid(), "
        "'rows': json.loads(sys.argv[2])}, ensure_ascii=False))\n",
        encoding='utf-8',
    )
    targets = [{'hwnd': 1, 'control': 'Книга — 😀'}]
    assert module.observe(SimpleNamespace(Yield=lambda: None), targets, 10) == targets
