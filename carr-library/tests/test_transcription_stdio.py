"""Actual synthetic worker stdio; no private worker, model, or ASR inference."""
from contextlib import contextmanager
import json

import pytest

from carr_library import transcription_service as service
from tests import test_transcription_service as protocol
from tests.test_transcription_service import prepared_environment, real_protocol_child


@pytest.mark.parametrize('ambient_utf8', ['0', '1'])
def test_isolated_worker_can_log_unicode_with_hostile_ambient_encoding(
        prepared_environment, real_protocol_child, monkeypatch, tmp_path, ambient_utf8):
    # The real Windows 3.11 redirected stream can use a legacy code page.
    # Explicit UTF-8 mode must work independently of inherited PYTHON* values.
    # C.UTF-8 also makes the pre-fix missing-mode failure reproducible on Linux.
    monkeypatch.setenv('LC_ALL', 'C.UTF-8')
    monkeypatch.setenv('PYTHONUTF8', ambient_utf8)
    monkeypatch.setenv('PYTHONIOENCODING', 'cp1252:strict')
    foreign = tmp_path / 'foreign-python'
    foreign.mkdir()
    (foreign / 'sitecustomize.py').write_text(
        'import sys\nsys.stdout.reconfigure(encoding="cp1252", errors="strict")\n',
        encoding='utf-8')
    monkeypatch.setenv('PYTHONPATH', str(foreign))
    prelude = r'''
import json, sys
from pathlib import Path
job = Path(sys.argv[sys.argv.index('--job-dir') + 1])
observation = dict(utf8_mode=sys.flags.utf8_mode, isolated=sys.flags.isolated,
                  ignore_environment=sys.flags.ignore_environment,
                  no_user_site=sys.flags.no_user_site,
                  dont_write_bytecode=sys.flags.dont_write_bytecode,
                  stdout=sys.stdout.encoding, stderr=sys.stderr.encoding,
                  search_path=list(sys.path))
(job / 'stdio-observation.json').write_text(json.dumps(observation), encoding='utf-8')
assert observation['utf8_mode'] == 1, 'The isolated worker did not enable UTF-8 mode'
assert all(observation[key] == 1 for key in
           ('isolated', 'ignore_environment', 'no_user_site', 'dont_write_bytecode'))
print('Завантажую локальну модель: Україна — 日本語 🎧', flush=True)
print('Діагностика: український текст — 日本語 🎧', file=sys.stderr, flush=True)
'''
    monkeypatch.setattr(protocol, 'CHILD', prelude + protocol.CHILD)
    original_file = service.tempfile.TemporaryFile
    retained = []

    @contextmanager
    def observe_output(*args, **kwargs):
        with original_file(*args, **kwargs) as output:
            try:
                yield output
            finally:
                output.seek(0)
                retained.append(output.read(4097))

    monkeypatch.setattr(service.tempfile, 'TemporaryFile', observe_output)
    app, manifest, source, settings = prepared_environment(settings={
        'output_txt': True, 'output_srt': True, 'output_vtt': True, 'output_json': True,
    })
    identity = app.prepare([source], manifest, settings, title='Unicode worker logging')
    try:
        completed = app.run(identity, manifest, timeout=10)
    except Exception as error:
        observed = app._job(identity) / 'stdio-observation.json'
        if observed.is_file():
            error.add_note('Synthetic child stdio: ' + observed.read_text(encoding='utf-8'))
        if retained:
            error.add_note('Synthetic child output: ' + retained[0].decode('utf-8', errors='replace'))
        raise
    observation = json.loads((app._job(identity) / 'stdio-observation.json').read_text(encoding='utf-8'))
    assert completed['output_count'] == 4
    assert observation['utf8_mode'] == 1
    assert observation['stdout'].lower().replace('_', '-') == 'utf-8'
    assert observation['stderr'].lower().replace('_', '-') == 'utf-8'
    assert str(foreign) not in observation['search_path']
    assert len(retained) == 1 and len(retained[0]) <= 4096
    transcript = retained[0].decode('utf-8')
    assert 'Завантажую локальну модель: Україна — 日本語 🎧' in transcript
    assert 'Діагностика: український текст — 日本語 🎧' in transcript
    assert not tuple(manifest.parent.rglob('*.pyc'))
