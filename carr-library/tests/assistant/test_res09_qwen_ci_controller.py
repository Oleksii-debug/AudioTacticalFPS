"""Source diagnostic regressions; no server, model download or inference."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/res09_qwen_ci_controller.py'
SPEC = importlib.util.spec_from_file_location('res09_qwen_ci_controller', SCRIPT)
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)
PRODUCT = Path(os.environ.get('RES09_PREFLIGHT_PRODUCT', SCRIPT.parents[2])).resolve(strict=True)
HEAD = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=PRODUCT, text=True).strip()


def test_source_environment_replaces_inherited_roots_and_omits_credentials(monkeypatch):
    monkeypatch.setenv('PYTHONPATH', '/unrelated/source')
    monkeypatch.setenv('RES09_TEST_SECRET', 'never forward this')
    environment = controller.source_environment(PRODUCT)
    assert environment['PYTHONPATH'].split(os.pathsep) == [
        str(PRODUCT / 'carr-library/src'), str(PRODUCT / 'carr-library')]
    assert 'RES09_TEST_SECRET' not in environment
    assert environment['PYTHONDONTWRITEBYTECODE'] == '1'


def test_real_fresh_child_imports_application_and_bootstrap_from_selected_product(tmp_path):
    receipt = controller.import_preflight(
        PRODUCT, HEAD, controller.source_environment(PRODUCT), tmp_path)
    assert receipt['source_commit'] == HEAD and receipt['status'] == 'SOURCE_IMPORTS_PASS'
    assert receipt['origins']['carr_library.application']['paths'] == [
        'carr-library/src/carr_library/application.py']
    assert receipt['origins']['bootstrap.vendor.cairn_extractors.hasher']['paths'] == [
        'carr-library/bootstrap/vendor/cairn_extractors/hasher.py']
    assert len(receipt['module_sha256']) == 7


def test_fresh_child_reproduces_missing_bootstrap_root_without_pytest_path_help(tmp_path, capsys):
    environment = controller.source_environment(PRODUCT)
    environment['PYTHONPATH'] = str(PRODUCT / 'carr-library/src')
    with pytest.raises(RuntimeError, match='Fresh application source imports failed before model download'):
        controller.import_preflight(PRODUCT, HEAD, environment, tmp_path)
    assert "ModuleNotFoundError: No module named 'bootstrap'" in (
        tmp_path / 'source-import-preflight.log').read_text(encoding='utf-8')
    report = json.loads(capsys.readouterr().out.split(' ', 1)[1])
    assert report['file'] == 'source-import-preflight.log' and not report['truncated']


def test_fresh_child_rejects_another_source_checkpoint(tmp_path):
    with pytest.raises(RuntimeError, match='Fresh application source imports failed before model download'):
        controller.import_preflight(PRODUCT, '0' * 40, controller.source_environment(PRODUCT), tmp_path)
    assert 'selected product checkout is not the requested commit' in (
        tmp_path / 'source-import-preflight.log').read_text(encoding='utf-8')


def test_failed_child_log_is_bounded_and_json_escaped(tmp_path, capsys):
    path = tmp_path / 'public-case.log'
    path.write_bytes(b'earlier public output\n' * 4096 + b'\n::error::untrusted model text\n')
    controller.print_failure_log(path)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1 and lines[0].startswith('PUBLIC_PROBE_FAILURE_LOG ')
    report = json.loads(lines[0].split(' ', 1)[1])
    assert report['bytes'] == path.stat().st_size and report['tail_bytes'] == 32 * 1024
    assert report['truncated'] and report['text'].endswith('\n::error::untrusted model text\n')
