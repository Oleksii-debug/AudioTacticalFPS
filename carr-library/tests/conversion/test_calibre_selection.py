"""Incoming Calibre boundaries, reconciled to the current qualified tool owner.

The fixtures are synthetic admission data. Actual vendor and document-format
qualification remains separate; CHM and DjVu keep their dedicated current
adapters and their existing complete fixture populations.
"""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import time

import pytest

from carr_library.audio.jobs import file_identity, regular_file
from carr_library.conversion import ConversionBudget, ConversionError, ConversionService, ConversionUnavailable
from carr_library.conversion import legacy, legacy_runtime
from carr_library.conversion.adapters import selected_records
from carr_library.conversion.capabilities import capabilities
from carr_library.conversion.worker import convert_request
from carr_library.extract.page_ocr import Config

FIXTURES = runpy.run_path(str(Path(__file__).with_name('legacy_fixtures.py')))


def installed(tmp_path, layout='windows'):
    root = tmp_path / 'Книги runtime Ω'
    root.mkdir()
    names = (('ebook-convert.exe', 'calibre-debug.exe', 'python.zip')
             if layout == 'windows' else ('ebook-convert', 'calibre-debug', 'libpython.so'))
    for name in names:
        (root / name).write_bytes(('Synthetic admission-only component: ' + name).encode())
    return root / names[0]


def header(suffix):
    if suffix in ('.azw', '.azw3', '.mobi', '.prc'):
        value = bytearray(FIXTURES['palm']())
        if suffix != '.prc':
            value[60:68] = b'BOOKMOBI'
        return bytes(value)
    if suffix == '.tcr':
        return FIXTURES['tcr'](b'Original bounded book.')
    if suffix == '.lit':
        return b'ITOLITLS' + struct.pack('<I', 1) + b'\0' * 80
    if suffix == '.chm':
        return FIXTURES['sample_chm']()
    return FIXTURES['iff'](b'DJVU', (b'INFO', b'\0' * 10))


def selected(path, stage):
    return legacy_runtime.ToolSelection.capture(path, 'calibre').snapshot(stage)


def request(stage, suffix, raw, selection):
    source = stage / ('source' + suffix)
    source.write_bytes(raw)
    return dict(action='convert', source=str(source), output=str(stage / 'reading.txt'),
        report=str(stage / 'details.json'), sha256=sha256(raw).hexdigest(), source_size=len(raw),
        budget=asdict(ConversionBudget()), ocr_config=asdict(Config()), timeout=120.0,
        adapter=dict(kind='calibre', runtime=selection))


def simulated_output(monkeypatch, raw='Точний український текст Ω.\n'.encode('utf-8')):
    calls = []
    def run(args, stage, deadline, **options):
        calls.append((args, stage, options))
        # Current fixed wrapper: debug, --run-without-debug, -e, script, --,
        # source, output, runtime, maximum. No document-controlled argv.
        Path(args[6]).write_bytes(raw)
        return b''
    monkeypatch.setattr(legacy, '_run', run)
    return calls


@pytest.mark.parametrize('layout', ['windows', 'linux'])
def test_core_selection_and_snapshot_bind_real_files_without_executing(tmp_path, monkeypatch, layout):
    path = installed(tmp_path, layout)
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('Admission executed a synthetic core.'))
    descriptor = selected(path, tmp_path)
    value = legacy_runtime._load(descriptor, tmp_path, 'calibre', time.monotonic() + 10)
    assert path.parent / value['executable'] == path and len(value['files']) == 3
    for row in value['files']:
        component = path.parent / row['name']
        assert row['identity'] == list(file_identity(regular_file(component)))
        assert row['sha256'] == sha256(component.read_bytes()).hexdigest()
    assert len(json.dumps(descriptor).encode()) < 1000
    assert descriptor['sha256'] == sha256((tmp_path / legacy_runtime.INVENTORY_NAME).read_bytes()).hexdigest()


@pytest.mark.parametrize('suffix', sorted(legacy.LEGACY_SUFFIXES))
def test_legacy_extension_never_activates_an_implicit_runtime(tmp_path, monkeypatch, suffix):
    source = tmp_path / ('original' + suffix)
    source.write_bytes(header(suffix))
    output = tmp_path / 'output'
    output.mkdir()
    from carr_library.conversion import service
    monkeypatch.setattr(service, '_invoke', lambda *a, **k: pytest.fail('An unselected tool reached the worker.'))
    with pytest.raises(ConversionUnavailable, match='explicitly'):
        ConversionService(output, input_roots=(source,)).extract(source, 'reading.txt')
    row = next(row for row in capabilities() if row['extension'] == suffix)
    assert row['available'] is False and row['qualification'] == 'explicit_selection_required'
    assert list(output.iterdir()) == []


def test_selected_calibre_does_not_implicitly_admit_other_tools():
    rows = {row['extension']: row for row in capabilities(calibre_selected=True)}
    assert all(rows[key]['available'] for key in legacy.CALIBRE_SUFFIXES)
    assert not any(rows[key]['available'] for key in ('.chm', '.djvu', '.doc', '.pdb', '.rtf', '.png'))
    assert 'Embedded UTF-8 text' in rows['.djvu']['limitation']


@pytest.mark.parametrize('change', ['missing-core', 'alias-core', 'relative-path', 'wrong-name', 'empty-core'])
def test_incomplete_or_unbound_installation_is_refused_before_launch(tmp_path, change):
    path = installed(tmp_path)
    core = path.with_name('calibre-debug.exe')
    if change == 'missing-core':
        core.unlink()
    elif change == 'alias-core':
        os.link(core, tmp_path / 'external-core-alias')
    elif change == 'relative-path':
        path = Path('ebook-convert.exe')
    elif change == 'wrong-name':
        path = path.with_name('foreign.exe')
        path.write_bytes(b'not an admitted tool')
    else:
        path.write_bytes(b'')
    with pytest.raises((OSError, ValueError, RuntimeError)):
        legacy_runtime.ToolSelection.capture(path, 'calibre')


@pytest.mark.parametrize('change', ['changed-bytes', 'replace-root', 'new-python-library'])
def test_queued_converter_selection_cannot_change_before_the_owned_worker(tmp_path, monkeypatch, change):
    path = installed(tmp_path)
    source, output = tmp_path / 'original.mobi', tmp_path / 'output'
    source.write_bytes(header('.mobi'))
    output.mkdir()
    converter = ConversionService(output, input_roots=(source,), calibre=path)
    if change == 'changed-bytes':
        path.write_bytes(b'changed runtime')
    elif change == 'replace-root':
        path.parent.rename(tmp_path / 'retained-old-runtime')
        installed(tmp_path)
    else:
        (path.parent / 'python312.dll').write_bytes(b'additional Python runtime')
    from carr_library.conversion import service
    monkeypatch.setattr(service, '_invoke', lambda *a, **k: pytest.fail('Changed authority reached the native worker.'))
    with pytest.raises((ValueError, RuntimeError)):
        converter.extract(source, 'reading.txt')
    assert list(output.iterdir()) == [] and source.read_bytes() == header('.mobi')


@pytest.mark.parametrize('change', ['hash', 'identity', 'foreign-root', 'extra-field', 'extra-row', 'missing-row'])
def test_worker_refuses_modified_selected_inventory(tmp_path, change):
    path = installed(tmp_path)
    descriptor = selected(path, tmp_path)
    manifest = tmp_path / legacy_runtime.INVENTORY_NAME
    value = json.loads(manifest.read_bytes())
    if change == 'hash':
        value['files'][0]['sha256'] = '0' * 64
    elif change == 'identity':
        value['files'][0]['identity'][1] += 1
    elif change == 'foreign-root':
        value['root_identity'][1] += 1
    elif change == 'extra-field':
        value['command'] = '--run-plugin'
    elif change == 'extra-row':
        value['files'].append(dict(value['files'][0]))
    else:
        value['files'].pop()
    raw = (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()
    manifest.write_bytes(raw)
    descriptor.update(bytes=len(raw), sha256=sha256(raw).hexdigest())
    with pytest.raises((ValueError, RuntimeError)):
        legacy_runtime._load(descriptor, tmp_path, 'calibre', time.monotonic() + 10)


@pytest.mark.parametrize('suffix', sorted(legacy.CALIBRE_SUFFIXES))
def test_false_format_header_is_refused_before_native_admission(tmp_path, monkeypatch, suffix):
    monkeypatch.setattr(legacy, 'admitted_runtime', lambda *a, **k: pytest.fail('Invalid format reached runtime admission.'))
    with pytest.raises(ConversionError):
        legacy._calibre(tmp_path / ('source' + suffix), b'renamed unrelated content',
                        suffix, ConversionBudget(), time.monotonic() + 10, {})


@pytest.mark.parametrize('suffix', sorted(legacy.CALIBRE_SUFFIXES))
def test_fixed_plain_text_arguments_and_source_lineage_for_every_enabled_family(tmp_path, monkeypatch, suffix):
    path = installed(tmp_path)
    selection = selected(path, tmp_path)
    source = tmp_path / ('source' + suffix)
    source.write_bytes(header(suffix))
    original = source.read_bytes()
    calls = simulated_output(monkeypatch)
    engine, separator, records, notices = selected_records(source, original, suffix, Config(),
        ConversionBudget(), time.monotonic() + 10, {'kind': 'calibre', 'runtime': selection})
    assert source.read_bytes() == original and engine == 'selected-calibre-' + suffix[1:]
    assert separator == '\n\n' and len(records) == 1 and records[0]['physical_index'] is None
    assert records[0]['raw_text'] == 'Точний український текст Ω.\n'
    assert records[0]['logical_locator']['location_kind'] == 'converted_plain_text'
    assert records[0]['logical_locator']['source_format'] == suffix
    assert records[0]['status'] == 'review_required'
    assert calls[0][0] == [path.with_name('calibre-debug.exe'), '--run-without-debug', '-e',
        tmp_path / 'calibre_guard.py', '--', source, tmp_path / 'calibre.txt', path.parent,
        str(ConversionBudget().max_text_bytes)]
    env = calls[0][2]['environment']
    assert Path(env['CALIBRE_CONFIG_DIRECTORY']).is_relative_to(tmp_path)
    assert env['CALIBRE_ALLOW_PYTHON_TEMPLATES'] == '0'
    assert 'selected_native_tool_is_not_an_os_sandbox' in notices
    assert 'network_and_external_programs_disabled_in_fixed_wrapper' in notices


@pytest.mark.parametrize('raw', [b'', b' \n\t', b'a\0b', b'\xff'], ids=['empty', 'whitespace', 'nul', 'invalid-utf8'])
def test_invalid_or_empty_converter_text_is_not_accepted(tmp_path, monkeypatch, raw):
    path = installed(tmp_path)
    selection = selected(path, tmp_path)
    message = request(tmp_path, '.mobi', header('.mobi'), selection)
    simulated_output(monkeypatch, raw)
    with pytest.raises((ValueError, UnicodeError)):
        convert_request(message)
    assert not (tmp_path / 'details.json').exists()


def test_private_environment_does_not_inherit_user_plugins_python_hooks_or_secrets(tmp_path, monkeypatch):
    for name in ('CALIBRE_DEVELOP_FROM', 'CALIBRE_PORTABLE_BUILD', 'PYTHONPATH', 'PYTHONHOME',
                 'SSLKEYLOGFILE', 'HTTP_PROXY', 'HTTPS_PROXY', 'OPENAI_API_KEY', 'HOME'):
        monkeypatch.setenv(name, '/unselected/private-value')
    observed = {}
    class Process:
        returncode = 0
        def poll(self): return 0
        def wait(self): return 0
    def launch(args, **options):
        observed.update(options)
        return Process()
    monkeypatch.setattr(subprocess, 'Popen', launch)
    legacy._run([sys.executable], tmp_path, time.monotonic() + 10,
                maximum=1024, stage_limit=1024 * 1024)
    environment = observed['env']
    assert not any(key in environment for key in ('CALIBRE_DEVELOP_FROM', 'CALIBRE_PORTABLE_BUILD',
        'PYTHONPATH', 'PYTHONHOME', 'SSLKEYLOGFILE', 'HTTP_PROXY', 'HTTPS_PROXY', 'OPENAI_API_KEY', 'HOME'))
    assert environment['PYTHONDONTWRITEBYTECODE'] == '1'
    assert environment['TMPDIR'] == str(tmp_path)


def test_worker_and_parent_publish_existing_reading_pair_with_exact_provenance(tmp_path, monkeypatch):
    path = installed(tmp_path)
    source, output = tmp_path / 'Обрана книга Ω.mobi', tmp_path / 'reading'
    source.write_bytes(header('.mobi'))
    original = source.read_bytes()
    output.mkdir()
    from carr_library.conversion import service, worker
    simulated_output(monkeypatch)
    observed = []
    def invoke(message, **options):
        observed.append(message)
        return worker.convert_request(message)
    monkeypatch.setattr(service, '_invoke', invoke)
    converter = ConversionService(output, input_roots=(source,), calibre=path)
    result = converter.extract(source, 'copy.txt')
    assert result.path.read_text('utf-8') == 'Точний український текст Ω.\n'
    assert result.report['source_sha256'] == sha256(original).hexdigest()
    assert result.report['text_sha256'] == sha256(result.path.read_bytes()).hexdigest()
    assert result.report['verified_for_quotation'] is False and result.report['original_modified'] is False
    assert result.report_path.is_file() and source.read_bytes() == original
    assert observed[0]['adapter']['kind'] == 'calibre'
    with pytest.raises(FileExistsError):
        converter.extract(source, 'copy.txt')
    assert len(observed) == 1


@pytest.mark.parametrize('kind', ['source-snapshot', 'selected-core'])
def test_actual_parent_readers_remain_held_through_the_outer_worker(tmp_path, monkeypatch, kind):
    path = installed(tmp_path)
    source, output = tmp_path / 'original.mobi', tmp_path / 'reading'
    source.write_bytes(header('.mobi'))
    output.mkdir()
    from carr_library.conversion import service, worker
    simulated_output(monkeypatch)
    attempts = []
    def invoke(message, **options):
        selected_path = Path(message['source']) if kind == 'source-snapshot' else path
        old = selected_path.read_bytes()
        try:
            with selected_path.open('r+b') as stream:
                stream.write(b'X' * len(old)); stream.flush(); os.fsync(stream.fileno())
                stream.seek(0); stream.write(old); stream.flush(); os.fsync(stream.fileno())
        except PermissionError:
            attempts.append('denied')
        else:
            attempts.append('changed')
        return worker.convert_request(message)
    monkeypatch.setattr(service, '_invoke', invoke)
    converter = ConversionService(output, input_roots=(source,), calibre=path)
    if os.name == 'nt':
        result = converter.extract(source, 'copy.txt')
        assert result.path.is_file() and attempts == ['denied']
    else:
        with pytest.raises((ValueError, RuntimeError)):
            converter.extract(source, 'copy.txt')
        assert attempts == ['changed'] and list(output.iterdir()) == []


def test_early_cancellation_never_admits_native_code(tmp_path, monkeypatch):
    path = installed(tmp_path)
    selection = legacy_runtime.ToolSelection.capture(path, 'calibre')
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('Cancelled selection executed code.'))
    with pytest.raises(InterruptedError):
        selection.snapshot(tmp_path, cancelled=lambda: True)
    assert not (tmp_path / legacy_runtime.INVENTORY_NAME).exists()


def test_native_invocation_inherits_existing_owner_and_uses_fixed_binary_streams(tmp_path, monkeypatch):
    captured = {}
    class Process:
        returncode = 0
        def poll(self): return self.returncode
        def wait(self):
            captured['waited'] = True
            return 0
    def launch(args, **options):
        captured.update(args=args, options=options)
        options['stdout'].write(b'bounded diagnostic')
        options['stdout'].flush()
        return Process()
    monkeypatch.setattr(subprocess, 'Popen', launch)
    result = legacy._run([str(Path(sys.executable).absolute()), '--version'], tmp_path,
        time.monotonic() + 10, maximum=1024, stage_limit=1024 * 1024)
    assert result == b'bounded diagnostic'
    assert captured['options']['start_new_session'] is False
    assert captured['options']['shell'] is False and captured['options']['stdin'] == subprocess.DEVNULL
    assert captured['waited'] and captured['options']['stdout'].closed and captured['options']['stderr'].closed


def test_fast_finished_child_cannot_bypass_diagnostic_byte_limit(tmp_path, monkeypatch):
    class Process:
        returncode = 0
        def poll(self): return 0
        def wait(self): return 0
    def launch(args, **options):
        options['stderr'].write(b'x' * (256 * 1024 + 1))
        options['stderr'].flush()
        return Process()
    monkeypatch.setattr(subprocess, 'Popen', launch)
    with pytest.raises(ConversionError, match='diagnostic budget'):
        legacy._run([sys.executable], tmp_path, time.monotonic() + 10,
                    maximum=1024, stage_limit=1024 * 1024)


def test_expired_adapter_never_starts_another_native_child(tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('An expired adapter launched a child.'))
    with pytest.raises(TimeoutError):
        legacy._run([sys.executable], tmp_path, time.monotonic() - 1,
                    maximum=1024, stage_limit=1024 * 1024)


@pytest.mark.parametrize('kind', ['bytes', 'entries', 'aliased-stage'])
def test_existing_complete_staging_bounds_are_retained(tmp_path, monkeypatch, kind):
    stage = tmp_path / 'private'
    stage.mkdir()
    (stage / 'owned').write_bytes(b'1234')
    maximum = 3 if kind == 'bytes' else 100
    if kind == 'entries':
        from carr_library.conversion import office
        monkeypatch.setattr(office, 'MAX_STAGE_ENTRIES', 1)
        (stage / 'other').write_bytes(b'1')
    elif kind == 'aliased-stage':
        os.link(stage / 'owned', tmp_path / 'outside-alias')
    with pytest.raises((ValueError, RuntimeError)):
        legacy._stage_usage(stage, maximum, time.monotonic() + 10)


def test_prc_palmdoc_family_is_admitted_without_enabling_arbitrary_pdb():
    legacy._calibre_header(FIXTURES['palm'](), '.prc')
    foreign = bytearray(FIXTURES['palm']())
    foreign[60:68] = b'foreign!'
    with pytest.raises(ConversionError):
        legacy._calibre_header(bytes(foreign), '.prc')
    with pytest.raises(ConversionError):
        legacy._calibre_header(FIXTURES['palm'](), '.azw3')
