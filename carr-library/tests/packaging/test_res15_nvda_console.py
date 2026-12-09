"""Console diagnostics must not hide an actual NVDA child failure."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path

import pytest


@pytest.fixture
def probe():
    path = Path(__file__).resolve().parents[2] / 'scripts' / 'windows_nvda_smoke.py'
    spec = importlib.util.spec_from_file_location('res15_nvda_console_probe', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(params=['cp1252', 'ascii'])
def console(request):
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding=request.param, errors='strict', write_through=True)
    def invoke(function, *args):
        with redirect_stdout(stream):
            function(*args)
        return raw.getvalue()
    yield invoke
    stream.detach()


def test_child_report_unicode_roundtrip(probe, console, tmp_path):
    path = tmp_path / 'result.json'
    report = {'status': 'FAIL', 'error': 'Помилка читання — 😀', 'path': 'D:\\Тест\\книга'}
    original = json.dumps(report, ensure_ascii=False).encode('utf-8')
    path.write_bytes(original)
    line = console(probe.print_child_failure, path).decode('ascii')
    assert line.startswith('ACTUAL_NVDA_CHILD_FAILURE ')
    assert json.loads(line.removeprefix('ACTUAL_NVDA_CHILD_FAILURE ')) == report
    assert path.read_bytes() == original


def test_child_report_invalid_utf8(probe, console, tmp_path):
    path = tmp_path / 'result.json'
    path.write_bytes(b'{"error":"\xff"}')
    line = console(probe.print_child_failure, path).decode('ascii')
    assert json.loads(line.removeprefix('ACTUAL_NVDA_CHILD_FAILURE ')) == {'error': '\ufffd'}
    assert path.read_bytes() == b'{"error":"\xff"}'


def test_child_report_missing(probe, console, tmp_path):
    assert not console(probe.print_child_failure, tmp_path / 'missing.json')


def test_child_report_read_error(probe, console, tmp_path, monkeypatch):
    path = tmp_path / 'result.json'
    path.write_text('{}', encoding='utf-8')
    original_open = Path.open
    def denied(self, *args, **kwargs):
        if self == path:
            raise PermissionError('Відмовлено в доступі')
        return original_open(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', denied)
    assert b'ACTUAL_NVDA_CHILD_FAILURE Unable to read child failure report:' in console(probe.print_child_failure, path)


def test_summary_preserves_failure(probe, console):
    report = {'status': 'FAIL', 'error': 'Помилка 😀', 'languages': [], 'source_sha256': {}}
    assert json.loads(console(probe.print_report_summary, report).decode('ascii')) == {'status': 'FAIL', 'error': 'Помилка 😀'}
