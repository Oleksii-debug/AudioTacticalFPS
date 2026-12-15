"""Current-service CLI acceptance. Synthetic peer tests are not ASR qualification."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from carr_library import transcription_cli as cli
from carr_library.audio.jobs import read_json
from carr_library.runtime_settings import EngineProfileStore
from carr_library.transcription_service import TranscriptionService
from tests.test_transcription_service import prepared_environment, real_protocol_child


def invoke(service, capsys, *args):
    code = cli.main(['--data-dir', str(service.library_root), *map(str, args)])
    output = capsys.readouterr()
    return code, json.loads(output.out) if output.out else None, output.err


def pin(manifest):
    return hashlib.sha256(manifest.read_bytes()).hexdigest()


def selection(manifest):
    return ['--manifest', str(manifest), '--reviewed-sha256', pin(manifest)]


def test_inspection_registration_and_explicit_submit_do_not_launch(
        prepared_environment, capsys, monkeypatch):
    service, manifest, source, settings = prepared_environment()
    from carr_library.audio import capture_process
    monkeypatch.setattr(capture_process, 'start_owned_process',
                        lambda *a, **k: pytest.fail('Inspect/register/prepare must not execute code'))
    code, report, _ = invoke(service, capsys, 'inspect-runtime', '--manifest', manifest)
    assert code == 0 and report['manifest_sha256'] == pin(manifest)
    assert report['executed'] is False and report['quality'] == 'NOT_QUALIFIED'
    code, profile, _ = invoke(service, capsys, 'register-runtime', '--manifest', manifest,
                             '--reviewed-sha256', pin(manifest), '--name', 'Місцевий огляд ü')
    assert code == 0 and profile['enabled'] is True
    code, result, notices = invoke(service, capsys, 'submit', source, '--profile', profile['id'],
                                  '--language', 'uk', '--format', 'txt', '--format', 'srt')
    assert code == 0 and result['status'] == 'prepared' and not result['executed']
    definition = service.definition(result['id'])
    assert definition['settings']['language'] == 'uk'
    assert definition['settings']['output_srt'] is True
    assert definition['runtime_manifest_sha256'] == pin(manifest)
    assert result['id'] in notices
    assert not (service._job(result['id']) / 'execution.json').exists()


@pytest.mark.parametrize('arguments', [
    ['submit', 'input.mp3', '--manifest', 'manifest.json'],
    ['run', 'a' * 32, '--manifest', 'manifest.json', '--reviewed-sha256', 'G' * 64],
    ['resume', 'a' * 32, '--profile', 'b' * 32, '--timeout', 'nan'],
    ['submit', 'input.mp3', '--profile', 'b' * 32, '--beam-size', '0'],
    ['submit', 'input.mp3', '--profile', 'b' * 32, '--format', 'txt', '--format', 'txt'],
], ids=['missing-pin', 'invalid-pin', 'nonfinite-timeout', 'invalid-setting', 'duplicate-format'])
def test_invalid_flags_do_not_create_a_library(tmp_path, arguments):
    root = tmp_path / 'absent'
    with pytest.raises(SystemExit) as error:
        cli.main(['--data-dir', str(root), *arguments])
    assert error.value.code == 2
    assert not root.exists()


def test_manifest_replacement_after_cli_selection_is_not_implicitly_accepted(
        prepared_environment, capsys, monkeypatch):
    service, manifest, source, _ = prepared_environment()
    original = cli._selected_runtime
    def replace_after_selection(*args):
        chosen = original(*args)
        manifest.write_bytes(manifest.read_bytes() + b' ')
        return chosen
    monkeypatch.setattr(cli, '_selected_runtime', replace_after_selection)
    code, result, error = invoke(service, capsys, 'submit', source, *selection(manifest))
    assert code == 1 and result is None
    assert service.jobs() == () and 'error' in error
    assert source.exists()


def test_disabled_registered_profile_cannot_prepare(prepared_environment, capsys):
    service, manifest, source, _ = prepared_environment()
    store = EngineProfileStore(service.library_root)
    profile = store.register(manifest, expected_sha256=pin(manifest), name='Selected')
    store.set_enabled(profile.id, False)
    code, _, error = invoke(service, capsys, 'submit', source, '--profile', profile.id)
    assert code == 1 and service.jobs() == ()
    assert 'disabled' in error


def test_recursive_scan_is_explicit_and_frozen_at_prepare(prepared_environment, capsys):
    service, manifest, source, _ = prepared_environment()
    folder = source.parent / 'selected'
    folder.mkdir()
    shutil.copyfile(source, folder / 'one.mp3')
    code, _, error = invoke(service, capsys, 'submit', folder, *selection(manifest))
    assert code == 1 and service.jobs() == () and '--recursive' in error
    code, result, _ = invoke(service, capsys, 'submit', folder, '--recursive', *selection(manifest))
    assert code == 0
    (folder / 'later.mp3').write_bytes(b'Not part of the saved selection')
    assert len(service.definition(result['id'])['inputs']) == 1


def test_status_is_recorded_metadata_not_completion_authority(prepared_environment, capsys):
    service, manifest, source, settings = prepared_environment()
    identity = service.prepare([source], manifest, settings)
    service._state(service._job(identity), 'complete', 'a' * 32)
    code, status, _ = invoke(service, capsys, 'status', identity)
    assert code == 0 and status['recorded_state'] == 'complete'
    assert status['completion_verified'] is False
    code, _, _ = invoke(service, capsys, 'verify', identity)
    assert code == 1


def test_status_exposes_observed_failure_without_certifying_outputs(
        prepared_environment, real_protocol_child, capsys):
    service, manifest, source, settings = prepared_environment('nonzero')
    identity = service.prepare([source], manifest, settings)
    with pytest.raises(RuntimeError, match='exit code 3'):
        service.run(identity, manifest, timeout=10)
    code, status, _ = invoke(service, capsys, 'status', identity)
    assert code == 0 and status['recorded_state'] == 'failed'
    assert status['execution']['exit_code'] == 3
    assert status['execution']['termination'] == dict(phase='running', reason='worker_exit',
                                                    exit_observation='before_cleanup')
    assert status['completion_verified'] is False
    code, _, _ = invoke(service, capsys, 'verify', identity)
    assert code == 1


def test_controls_request_existing_worker_flags_without_claiming_acknowledgement(
        prepared_environment, capsys):
    service, manifest, source, settings = prepared_environment()
    identity = service.prepare([source], manifest, settings)
    job = service._job(identity)
    original = (job / 'job.json').read_bytes()
    for command, present in (('pause', True), ('continue', False)):
        code, response, _ = invoke(service, capsys, command, identity)
        assert code == 0 and response['acknowledged'] is False
        assert (job / 'pause.flag').exists() is present
    code, response, _ = invoke(service, capsys, 'cancel', identity)
    assert code == 0 and response['acknowledged'] is False
    assert (job / 'stop.flag').read_bytes() == b''
    assert (job / 'job.json').read_bytes() == original


def test_real_protocol_cli_run_restart_and_read_after_original_runtime_removal(
        prepared_environment, real_protocol_child, capsys):
    service, manifest, source, _ = prepared_environment()
    code, first, notices = invoke(service, capsys, 'submit', source, *selection(manifest),
                                  '--run', '--timeout', '10')
    assert code == 0 and first['input_count'] == 1
    identity = service.jobs()[0]['id']
    assert identity in notices and real_protocol_child
    code, second, _ = invoke(service, capsys, 'resume', identity, *selection(manifest), '--timeout', '10')
    assert code == 0 and second['run_id'] != first['run_id']
    assert list((service._job(identity) / 'history').iterdir())
    source.unlink()
    shutil.rmtree(manifest.parent)
    code, listed, _ = invoke(service, capsys, 'outputs', identity)
    assert code == 0 and listed['historical'] and not listed['runtime_current_verified']
    code, read, _ = invoke(service, capsys, 'read', identity)
    assert code == 0 and read['text'].startswith('Synthetic protocol text;')
    assert read['citation_authority'] is False


def test_zero_exit_without_receipt_does_not_become_cli_success(
        prepared_environment, real_protocol_child, capsys):
    service, manifest, source, _ = prepared_environment('zero_only')
    code, result, notices = invoke(service, capsys, 'submit', source, *selection(manifest),
                                  '--run', '--timeout', '10')
    assert code == 1 and result is None
    identity = service.jobs()[0]['id']
    assert identity in notices and 'prepared_job' in notices
    assert service.definition(identity)['inputs']


def test_reprepare_uses_retained_inputs_and_keeps_old_job_immutable(
        prepared_environment, capsys):
    service, manifest, source, settings = prepared_environment()
    old = service.prepare([source], manifest, settings)
    old_bytes = (service._job(old) / 'job.json').read_bytes()
    source.unlink()
    manifest.write_bytes(manifest.read_bytes() + b' ')
    code, new, _ = invoke(service, capsys, 'reprepare', old, *selection(manifest))
    assert code == 0 and new['id'] != old and not new['executed']
    assert (service._job(old) / 'job.json').read_bytes() == old_bytes
    assert service.definition(new['id'])['runtime_manifest_sha256'] == pin(manifest)
    assert service.definition(new['id'])['inputs'][0]['sha256'] == service.definition(old)['inputs'][0]['sha256']


@pytest.mark.parametrize('mode', ['separate', 'one_per_folder', 'one_whole_job'])
def test_reprepare_preserves_frozen_folder_groups_and_original_provenance(
        prepared_environment, capsys, tmp_path, mode):
    service, manifest, source, settings = prepared_environment()
    selected = tmp_path / 'original-set'
    nested = selected / 'chapter'
    nested.mkdir(parents=True)
    (selected / 'sample.wav').write_bytes(source.read_bytes())
    (nested / 'sample.wav').write_bytes(source.read_bytes() + b'other')
    settings = dict(settings, output_mode=mode)
    old = service.prepare([selected, source], manifest, settings, title='Frozen batch')
    before = service.definition(old)
    old_file = service._job(old) / 'job.json'
    old_bytes = old_file.read_bytes()
    shutil.rmtree(selected)
    source.unlink()
    # An unlisted file in retained storage is not part of the selection.
    (service._job(old) / before['inputs'][0]['root'] / 'extra.wav').write_bytes(b'extra')
    manifest.write_bytes(manifest.read_bytes() + b' ')
    code, new, _ = invoke(service, capsys, 'reprepare', old, *selection(manifest))
    assert code == 0 and new['id'] != old and not new['executed']
    after = service.definition(new['id'])
    assert after['inputs'] == before['inputs']
    assert after['source_provenance'] == before['source_provenance']
    assert after['settings'] == before['settings']
    assert after['title'] == before['title']
    assert after['runtime_manifest_sha256'] == pin(manifest)
    assert old_file.read_bytes() == old_bytes
    assert len(after['inputs']) == 3
    assert not list(service._job(new['id']).rglob('extra.wav'))


@pytest.mark.parametrize('enable', [False, True])
def test_reprepare_reverses_settings_on_retained_group_without_mutating_previous(
        prepared_environment, capsys, tmp_path, enable):
    service, manifest, source, settings = prepared_environment()
    folder = tmp_path / 'recordings'
    folder.mkdir()
    shutil.copyfile(source, folder / 'one.mp3')
    shutil.copyfile(source, folder / 'two.mp3')
    settings = dict(settings, output_mode='one_per_folder',
                    multilingual=not enable, vad_filter=not enable,
                    include_headers=not enable, condition_on_previous_text=not enable)
    old = service.prepare([folder], manifest, settings)
    before = service.definition(old)
    shutil.rmtree(folder)
    source.unlink()
    flags = (['--multilingual', '--vad', '--include-headers', '--previous-text']
             if enable else
             ['--no-multilingual', '--no-vad', '--no-include-headers', '--no-previous-text'])
    code, new, _ = invoke(service, capsys, 'reprepare', old, *selection(manifest),
                          *flags, '--language', 'uk',
                          '--format', 'txt', '--format', 'srt',
                          '--format', 'vtt', '--format', 'json')
    assert code == 0 and not new['executed'] and new['id'] != old
    after = service.definition(new['id'])
    assert after['inputs'] == before['inputs']
    assert after['source_provenance'] == before['source_provenance']
    assert after['settings'] == dict(before['settings'], language='uk',
        multilingual=enable, vad_filter=enable, include_headers=enable,
        condition_on_previous_text=enable, output_txt=True, output_srt=True,
        output_vtt=True, output_json=True)
    assert service.definition(old) == before
    assert not (service._job(new['id']) / 'execution.json').exists()


def test_separate_reading_edit_and_export_preserve_accepted_transcript(
        prepared_environment, real_protocol_child, capsys, tmp_path):
    service, manifest, source, settings = prepared_environment()
    identity = service.prepare([source], manifest, settings)
    service.run(identity, manifest, timeout=10)
    before = service.completed(identity)
    edit = tmp_path / 'edit.txt'
    edit.write_text('Мій окремий читальний текст ü.', encoding='utf-8')
    code, saved, _ = invoke(service, capsys, 'save-edit', identity, '--text-file', edit)
    assert code == 0 and saved['status'] == 'saved'
    from carr_library.reader.narration import NarrationStore
    project, checksum = NarrationStore(service.library_root).load(saved['project_id'])
    assert checksum == saved['sha256'] and project.current_text == edit.read_text(encoding='utf-8')
    assert project.original_text.startswith('Synthetic protocol text;')
    assert service.completed(identity)['outputs'] == before['outputs']
    destination = tmp_path / 'reading-export.txt'
    code, exported, _ = invoke(service, capsys, 'export-edit', project.id, '--output', destination)
    assert code == 0 and exported['status'] == 'complete'
    assert destination.read_text(encoding='utf-8') == project.current_text
    code, _, _ = invoke(service, capsys, 'export-edit', project.id, '--output', destination)
    assert code == 1 and destination.read_text(encoding='utf-8') == project.current_text


def test_top_level_route_and_isolated_installed_origin(prepared_environment, tmp_path):
    service, _, _, _ = prepared_environment()
    import carr_library
    import bootstrap
    package_root = str(Path(carr_library.__file__).resolve().parent.parent)
    bootstrap_root = str(Path(bootstrap.__file__).resolve().parent.parent)
    script = (
        'import pathlib,sys;'
        'sys.path[:0]=sys.argv[1:3];'
        'import carr_library,bootstrap;'
        'assert pathlib.Path(carr_library.__file__).resolve().parent.parent==pathlib.Path(sys.argv[1]);'
        'assert pathlib.Path(bootstrap.__file__).resolve().parent.parent==pathlib.Path(sys.argv[2]);'
        'from carr_library.__main__ import main;'
        'raise SystemExit(main(sys.argv[3:]))'
    )
    result = subprocess.run([sys.executable, '-I', '-B', '-c', script, package_root, bootstrap_root,
                             'transcription', '--data-dir', str(service.library_root), 'jobs'],
                            cwd=tmp_path, capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert result.returncode == 0, result.stderr[-4000:]
    assert json.loads(result.stdout) == []


@pytest.mark.parametrize('channel', ['stdout', 'stderr'])
def test_unicode_json_receipt_survives_actual_cp1252_output(monkeypatch, channel):
    from io import BytesIO, TextIOWrapper
    value = {'title': 'Україна 日本語 🎧', 'path': 'каталог/транскрипт.txt',
             'status': 'complete', 'message': 'Збережено без втрати тексту'}
    output = BytesIO()
    stream = TextIOWrapper(output, encoding='cp1252', errors='strict', newline='\n')
    try:
        with monkeypatch.context() as patch:
            patch.setattr(cli.sys, channel, stream)
            cli._write(value, stream=stream if channel == 'stderr' else None)
        encoded = output.getvalue()
        assert encoded.isascii()
        assert json.loads(encoded.decode('ascii')) == value
    finally:
        stream.detach()


@pytest.mark.parametrize('phase,expected', [
    ('prestop', InterruptedError),
    ('metadata_stop', InterruptedError),
    ('growth_stop', InterruptedError),
    ('ordinary_stop', InterruptedError),
    ('settlement_error', RuntimeError),
    ('oversize', ValueError),
    ('growth', ValueError),
    ('invalid_utf8', UnicodeDecodeError),
    ('normal', None),
])
def test_reading_edit_stop_before_size_diagnostic(tmp_path, monkeypatch, phase, expected):
    from contextlib import contextmanager
    from types import SimpleNamespace

    path = tmp_path / 'редагування.txt'
    if phase in ('metadata_stop', 'growth_stop', 'oversize', 'growth'):
        raw = b'x' * (8 * 1024**2 + 1)
    elif phase == 'invalid_utf8':
        raw = b'\xff'
    else:
        raw = '\ufeffУкраїнський текст'.encode('utf-8')
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    stopped = phase == 'prestop'
    metadata_calls, reader_calls = [], []
    real_regular, real_reader = cli.regular, cli.verified_reader

    def observe_size(value):
        nonlocal stopped
        metadata_calls.append(value)
        actual = real_regular(value)
        if phase == 'metadata_stop':
            stopped = True
        if phase in ('growth_stop', 'growth'):
            # Model a stale size observation without changing the opened file.
            return SimpleNamespace(st_size=1)
        return actual

    @contextmanager
    def observe_reader(value):
        nonlocal stopped
        reader_calls.append(value)
        with real_reader(value) as stream:
            yield stream
        if phase in ('growth_stop', 'ordinary_stop', 'settlement_error'):
            stopped = True
        if phase == 'settlement_error':
            raise RuntimeError('reader settlement failed')

    monkeypatch.setattr(cli, 'regular', observe_size)
    monkeypatch.setattr(cli, 'verified_reader', observe_reader)
    if expected is None:
        assert cli._edit_text(path, lambda: stopped) == 'Український текст'
    else:
        with pytest.raises(expected) as observed:
            cli._edit_text(path, lambda: stopped)
        assert type(observed.value) is expected
    if phase == 'prestop':
        assert not metadata_calls and not reader_calls
    elif phase in ('metadata_stop', 'oversize'):
        assert len(metadata_calls) == 1 and not reader_calls
    else:
        assert len(metadata_calls) == len(reader_calls) == 1
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
