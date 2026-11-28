"""Selected core/admission tests. Synthetic components are never called a qualified Calibre."""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from carr_library.audio.jobs import file_identity, regular_file
from carr_library.conversion import ConversionBudget, ConversionError, ConversionService, ConversionUnavailable
from carr_library.conversion import calibre
from carr_library.conversion.adapters import selected_records
from carr_library.conversion.capabilities import capabilities
from carr_library.extract.page_ocr import Config


def installed(tmp_path, layout='windows'):
    root = tmp_path / 'Книги runtime Ω'
    if layout == 'windows':
        executable = 'ebook-convert.exe'
        names = (executable, 'app/bin/calibre-launcher.dll', 'app/bin/python-lib.bypy.frozen',
                 'app/bin/python311.dll')
    else:
        executable = 'ebook-convert'
        names = (executable, 'bin/ebook-convert', 'lib/libcalibre-launcher.so',
                 'lib/calibre-extensions/python-lib.bypy.frozen', 'lib/libpython3.11.so.1.0')
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('Synthetic admission-only component: ' + name).encode())
    return root / executable


def header(suffix):
    if suffix in ('.azw', '.azw3', '.mobi', '.prc'):
        return b'\0' * 60 + b'BOOKMOBI' + b'\0' * 10
    return {'.chm': b'ITSF' + b'\0' * 80, '.lit': b'ITOLITLS' + b'\0' * 80,
            '.tcr': b'!!8-Bit!!' + b'\0' * 80,
            '.djvu': b'AT&TFORM' + b'\0' * 4 + b'DJVU' + b'\0' * 80}[suffix]


def simulated_output(monkeypatch, raw='Точний український текст Ω.\n'.encode('utf-8')):
    calls = []
    def run(args, stage, deadline, **options):
        calls.append((args, stage, options))
        if args[1] == '--version':
            return b'ebook-convert (calibre 9.19.0)\n', False
        Path(args[2]).write_bytes(raw)
        return b'', False
    monkeypatch.setattr(calibre, '_run', run)
    return calls


@pytest.mark.parametrize('layout', ['windows', 'linux'])
def test_core_selection_and_snapshot_bind_real_files_without_executing(tmp_path, monkeypatch, layout):
    path = installed(tmp_path, layout)
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('Admission executed a synthetic core.'))
    chosen = calibre.CalibreSelection.capture(path)
    value = chosen.snapshot()
    assert calibre._admit(value, time.monotonic() + 10) == path
    assert len(value['files']) in (4, 5)
    for row in value['files']:
        selected = path.parent / row['name']
        assert row['identity'] == list(file_identity(regular_file(selected)))
        assert row['sha256'] == sha256(selected.read_bytes()).hexdigest()
    assert json.dumps(value, ensure_ascii=False).encode() and len(json.dumps(value)) < 64000


@pytest.mark.parametrize('suffix', sorted(calibre.CALIBRE_SUFFIXES))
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
    assert all(rows[key]['available'] for key in calibre.CALIBRE_SUFFIXES)
    assert not any(rows[key]['available'] for key in ('.doc', '.pdb', '.rtf', '.png'))
    assert 'existing text layer' in rows['.djvu']['limitation']


@pytest.mark.parametrize('change', ['missing-core', 'alias-core', 'relative-path', 'wrong-name', 'empty-core'])
def test_incomplete_or_unbound_installation_is_refused_before_launch(tmp_path, change):
    path = installed(tmp_path)
    core = path.parent / 'app/bin/python-lib.bypy.frozen'
    if change == 'missing-core':
        core.unlink()
    elif change == 'alias-core':
        os.link(core, tmp_path / 'external-core-alias')
    elif change == 'relative-path':
        path = Path('ebook-convert.exe')
    elif change == 'wrong-name':
        path = path.with_name('calibre-debug.exe')
        path.write_bytes(b'not an admitted tool')
    else:
        core.write_bytes(b'')
    with pytest.raises((OSError, ValueError, RuntimeError)):
        calibre.CalibreSelection.capture(path)


@pytest.mark.parametrize('change', ['changed-bytes', 'replace-root', 'new-python-library'])
def test_queued_converter_selection_cannot_change_before_the_owned_worker(tmp_path, monkeypatch, change):
    path = installed(tmp_path)
    source, output = tmp_path / 'original.mobi', tmp_path / 'output'
    source.write_bytes(header('.mobi'))
    output.mkdir()
    selected = ConversionService(output, input_roots=(source,), calibre=path)
    if change == 'changed-bytes':
        path.write_bytes(b'changed runtime')
    elif change == 'replace-root':
        path.parent.rename(tmp_path / 'retained-old-runtime')
        installed(tmp_path)
    else:
        (path.parent / 'app/bin/python312.dll').write_bytes(b'additional Python runtime')
    from carr_library.conversion import service
    monkeypatch.setattr(service, '_invoke', lambda *a, **k: pytest.fail('Changed authority reached the native worker.'))
    with pytest.raises((ValueError, RuntimeError)):
        selected.extract(source, 'reading.txt')
    assert list(output.iterdir()) == [] and source.read_bytes() == header('.mobi')


@pytest.mark.parametrize('change', ['hash', 'identity', 'foreign-root', 'extra-field', 'extra-row', 'missing-row'])
def test_worker_refuses_modified_selected_inventory(tmp_path, change):
    path = installed(tmp_path)
    value = calibre.CalibreSelection.capture(path).snapshot()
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
    with pytest.raises((ValueError, RuntimeError)):
        calibre._admit(value, time.monotonic() + 10)


@pytest.mark.parametrize('suffix', sorted(calibre.CALIBRE_SUFFIXES))
def test_false_format_header_is_refused_before_native_admission(tmp_path, monkeypatch, suffix):
    monkeypatch.setattr(calibre, '_admit', lambda *a, **k: pytest.fail('Invalid format reached runtime admission.'))
    with pytest.raises(ConversionError, match='document-family'):
        calibre.calibre_records(tmp_path / ('source' + suffix), b'renamed unrelated content',
                                suffix, ConversionBudget(), time.monotonic() + 10, {})


@pytest.mark.parametrize('suffix', sorted(calibre.CALIBRE_SUFFIXES))
def test_fixed_plain_text_arguments_and_source_lineage_for_every_enabled_family(tmp_path, monkeypatch, suffix):
    path = installed(tmp_path)
    selection = calibre.CalibreSelection.capture(path).snapshot()
    source = tmp_path / ('source' + suffix)
    source.write_bytes(header(suffix))
    original = source.read_bytes()
    calls = simulated_output(monkeypatch)
    engine, separator, records, notices = selected_records(source, original, suffix, Config(),
        ConversionBudget(), time.monotonic() + 10, {'kind': 'calibre-book', 'runtime': selection})
    assert source.read_bytes() == original and engine == 'selected-calibre-' + suffix[1:]
    assert separator == '\n\n' and len(records) == 1 and records[0]['physical_index'] is None
    assert records[0]['raw_text'] == 'Точний український текст Ω.\n'
    assert records[0]['logical_locator']['pagination'] == 'not_reconstructed'
    assert records[0]['status'] == 'review_required'
    native_source = tmp_path / 'calibre-private/source.chm' if suffix == '.chm' else source
    assert calls[1][0] == [path, native_source, tmp_path / 'calibre-reading.txt',
        '--txt-output-encoding=utf-8', '--txt-output-formatting=plain', '--newline=unix', '--max-line-length=0']
    env = calls[1][2]['environment']
    assert Path(env['CALIBRE_CONFIG_DIRECTORY']).is_relative_to(tmp_path)
    assert env['CALIBRE_IGNORE_CUSTOM_PLUGINS'] == '1'
    assert 'selected_native_tool_is_not_an_os_sandbox' in notices
    if suffix == '.djvu':
        assert 'embedded_djvu_text_only_no_new_ocr' in notices


@pytest.mark.parametrize('raw', [b'', b' \n\t', b'a\0b', b'\xff'], ids=['empty', 'whitespace', 'nul', 'invalid-utf8'])
def test_invalid_or_empty_converter_text_is_not_accepted(tmp_path, monkeypatch, raw):
    path = installed(tmp_path)
    selection = calibre.CalibreSelection.capture(path).snapshot()
    source = tmp_path / 'source.mobi'
    source.write_bytes(header('.mobi'))
    simulated_output(monkeypatch, raw)
    with pytest.raises((ValueError, UnicodeError)):
        calibre.calibre_records(source, source.read_bytes(), '.mobi', ConversionBudget(),
                                time.monotonic() + 10, selection)


def test_private_environment_does_not_inherit_user_plugins_python_hooks_or_secrets(tmp_path, monkeypatch):
    for name in ('CALIBRE_DEVELOP_FROM', 'CALIBRE_PORTABLE_BUILD', 'PYTHONPATH', 'PYTHONHOME',
                 'SSLKEYLOGFILE', 'HTTP_PROXY', 'HTTPS_PROXY', 'OPENAI_API_KEY', 'HOME'):
        monkeypatch.setenv(name, '/unselected/private-value')
    environment = calibre._environment(tmp_path, tmp_path / 'selected-core')
    assert environment['HOME'] == str(tmp_path / 'home')
    assert not any(key in environment for key in ('CALIBRE_DEVELOP_FROM', 'CALIBRE_PORTABLE_BUILD',
        'PYTHONPATH', 'PYTHONHOME', 'SSLKEYLOGFILE', 'HTTP_PROXY', 'HTTPS_PROXY', 'OPENAI_API_KEY'))
    assert environment['QT_QPA_PLATFORM'] == 'offscreen'
    assert environment['CALIBRE_CONFIG_DIRECTORY'] != '/unselected/private-value'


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
    result = ConversionService(output, input_roots=(source,), calibre=path).extract(source, 'copy.txt')
    assert result.path.read_text('utf-8') == 'Точний український текст Ω.\n'
    assert result.report['source_sha256'] == sha256(original).hexdigest()
    assert result.report['text_sha256'] == sha256(result.path.read_bytes()).hexdigest()
    assert result.report['verified_for_quotation'] is False and result.report['original_modified'] is False
    assert result.report_path.is_file() and source.read_bytes() == original
    assert observed[0]['adapter']['kind'] == 'calibre-book'
    with pytest.raises(FileExistsError):
        ConversionService(output, input_roots=(source,), calibre=path).extract(source, 'copy.txt')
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
        selected = Path(message['source']) if kind == 'source-snapshot' else path
        old = selected.read_bytes()
        try:
            with selected.open('r+b') as stream:
                stream.write(b'X' * len(old))
                stream.flush()
                os.fsync(stream.fileno())
                stream.seek(0)
                stream.write(old)
                stream.flush()
                os.fsync(stream.fileno())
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
    selection = calibre.CalibreSelection.capture(path)
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('Cancelled selection executed code.'))
    with pytest.raises(InterruptedError):
        selection.snapshot(cancelled=lambda: True)


def test_native_invocation_inherits_existing_owner_and_uses_fixed_binary_streams(tmp_path, monkeypatch):
    captured = {}
    class Process:
        returncode = 0
        def poll(self):
            return self.returncode
        def wait(self):
            captured['waited'] = True
            return 0
    def launch(args, **options):
        captured.update(args=args, options=options)
        options['stdout'].write(b'bounded diagnostic')
        options['stdout'].flush()
        return Process()
    monkeypatch.setattr(subprocess, 'Popen', launch)
    environment = calibre._environment(tmp_path, tmp_path)
    result = calibre._run([str(Path(sys.executable).absolute()), '--version'], tmp_path,
                          time.monotonic() + 10, environment=environment)
    assert result == (b'bounded diagnostic', False)
    assert captured['options']['start_new_session'] is False
    assert captured['options']['shell'] is False and captured['options']['stdin'] == subprocess.DEVNULL
    assert captured['options']['env'] is environment and captured['waited']
    assert captured['options']['stdout'].closed and captured['options']['stderr'].closed


def test_fast_finished_child_cannot_bypass_diagnostic_byte_limit(tmp_path, monkeypatch):
    class Process:
        returncode = 0
        def poll(self):
            return 0
        def wait(self):
            return 0
    def launch(args, **options):
        options['stdout'].write(b'x' * (calibre.MAX_LOG_BYTES + 1))
        options['stdout'].flush()
        return Process()
    monkeypatch.setattr(subprocess, 'Popen', launch)
    with pytest.raises(ConversionError, match='diagnostics'):
        calibre._run([str(Path(sys.executable).absolute())], tmp_path, time.monotonic() + 10,
                     environment=calibre._environment(tmp_path, tmp_path))


def test_expired_adapter_never_starts_another_native_child(tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('An expired adapter launched a child.'))
    with pytest.raises(TimeoutError):
        calibre._run([str(Path(sys.executable).absolute())], tmp_path, time.monotonic() - 1,
                     environment=calibre._environment(tmp_path, tmp_path))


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
        calibre._stage_usage(stage, maximum, time.monotonic() + 10)


@pytest.mark.parametrize('version', [b'ebook-convert (calibre 9.19)\n',
                                     b'ebook-convert.exe (calibre 9.19.0)\r\n'],
                         ids=['linux-entrypoint', 'windows-entrypoint'])
def test_actual_upstream_entrypoint_version_names_are_accepted(tmp_path, monkeypatch, version):
    path = installed(tmp_path)
    selection = calibre.CalibreSelection.capture(path).snapshot()
    source = tmp_path / 'source.tcr'
    source.write_bytes(header('.tcr'))
    def run(args, stage, deadline, **options):
        if args[1] == '--version':
            return version, False
        Path(args[2]).write_text('Selected public reading fixture.', encoding='utf-8')
        return b'', False
    monkeypatch.setattr(calibre, '_run', run)
    result = calibre.calibre_records(source, source.read_bytes(), '.tcr', ConversionBudget(),
                                    time.monotonic() + 10, selection)
    assert result[2][0]['logical_locator']['converter'] == version.decode().strip()


def test_prc_palmdoc_family_is_admitted_without_enabling_arbitrary_pdb():
    calibre._input_header(b'\0' * 60 + b'TEXtREAd' + b'\0' * 10, '.prc')
    with pytest.raises(ConversionError):
        calibre._input_header(b'\0' * 60 + b'foreign!' + b'\0' * 10, '.prc')
    with pytest.raises(ConversionError):
        calibre._input_header(b'\0' * 60 + b'TEXtREAd' + b'\0' * 10, '.azw3')


@pytest.mark.parametrize('layout,version', [
    ('linux', b'ebook-convert (calibre 9.19.0)\nCreated by: Kovid Goyal <kovid@kovidgoyal.net>\n'),
    ('windows', b'ebook-convert.exe (calibre 9.19.0)\r\nCreated by: Kovid Goyal <kovid@kovidgoyal.net>\r\n'),
], ids=['upstream-lf', 'upstream-crlf'])
def test_exact_upstream_author_line_keeps_the_real_selected_record(tmp_path, monkeypatch, layout, version):
    path = installed(tmp_path, layout)
    selection = calibre.CalibreSelection.capture(path).snapshot()
    source = tmp_path / 'source.tcr'
    original = header('.tcr')
    source.write_bytes(original)
    reading = 'Selected public reading with exact source lineage Ω.\n'.encode('utf-8')
    calls = []
    def run(args, stage, deadline, **options):
        calls.append(tuple(args))
        if args[1] == '--version':
            return version, False
        Path(args[2]).write_bytes(reading)
        return b'', False
    monkeypatch.setattr(calibre, '_run', run)
    engine, separator, records, notices = calibre.calibre_records(
        source, original, '.tcr', ConversionBudget(), time.monotonic() + 10, selection)
    assert len(calls) == 2 and calls[0] == (path, '--version')
    assert calls[1] == (path, source, tmp_path / 'calibre-reading.txt',
        '--txt-output-encoding=utf-8', '--txt-output-formatting=plain', '--newline=unix', '--max-line-length=0')
    assert engine == 'selected-calibre-tcr' and separator == '\n\n' and len(records) == 1
    assert records[0]['raw_text'].encode('utf-8') == reading and source.read_bytes() == original
    assert records[0]['logical_locator']['converter'] == version.decode('utf-8').strip()
    assert records[0]['logical_locator']['output_sha256'] == sha256(reading).hexdigest()
    assert records[0]['status'] == 'review_required' and records[0]['physical_index'] is None
    assert 'converted_text_requires_source_fidelity_review' in notices
    assert calibre.CalibreSelection.capture(path).snapshot() == selection


@pytest.mark.parametrize('version', [
    b'foreign-convert (calibre 9.19.0)\nCreated by: Kovid Goyal <kovid@kovidgoyal.net>\n',
    b'ebook-convert (calibre 9.19.0)\nCreated by: Other Author <kovid@kovidgoyal.net>\n',
    b'ebook-convert (calibre 9.19.0)\nCreated by: Kovid Goyal <kovid@kovidgoyal.net>\nExtra output\n',
    b'Extra output\nebook-convert (calibre 9.19.0)\nCreated by: Kovid Goyal <kovid@kovidgoyal.net>\n',
    b'ebook-convert (calibre 9.19.0)\n\nCreated by: Kovid Goyal <kovid@kovidgoyal.net>\n',
    b'ebook-convert (calibre 9999.19.0)\nCreated by: Kovid Goyal <kovid@kovidgoyal.net>\n',
], ids=['foreign-entrypoint', 'foreign-byline', 'extra-line', 'leading-noise', 'extra-separator', 'unbounded-version'])
def test_foreign_or_noisy_version_refuses_before_reading_conversion(tmp_path, monkeypatch, version):
    path = installed(tmp_path)
    selection = calibre.CalibreSelection.capture(path).snapshot()
    source = tmp_path / 'source.tcr'
    original = header('.tcr')
    source.write_bytes(original)
    calls = []
    def run(args, stage, deadline, **options):
        calls.append(tuple(args))
        assert args == [path, '--version'], 'A refused version reached reading conversion.'
        return version, False
    monkeypatch.setattr(calibre, '_run', run)
    with pytest.raises(ConversionUnavailable, match='compatible bounded Calibre CLI'):
        calibre.calibre_records(source, original, '.tcr', ConversionBudget(),
                                time.monotonic() + 10, selection)
    assert calls == [(path, '--version')]
    assert not (tmp_path / 'calibre-reading.txt').exists() and source.read_bytes() == original
    assert calibre.CalibreSelection.capture(path).snapshot() == selection


def test_actual_live_child_can_retire_its_transient_directory(tmp_path, monkeypatch):
    """A Python fixture exercises real deletion, not Calibre qualification."""
    from carr_library.conversion import office

    transient, gate, removed = (tmp_path / name for name in ('transient', 'remove-now', 'removed'))
    original = tmp_path / 'retained-source'
    original.write_bytes(b'original bytes remain owned')
    real_directory = office.checked_directory
    observed = []

    def remove_at_directory_admission(path, **options):
        if Path(path) == transient and not observed:
            assert real_directory(path, **options) == transient.resolve()
            gate.write_bytes(b'remove')
            until = time.monotonic() + 5
            while not removed.is_file():
                if time.monotonic() >= until:
                    pytest.fail('The real child did not confirm transient directory removal.')
                time.sleep(.01)
            assert removed.read_bytes() == b'removed' and not transient.exists()
            try:
                return real_directory(path, **options)
            except ValueError as error:
                observed.append(error.args)
                raise
        return real_directory(path, **options)

    monkeypatch.setattr(office, 'checked_directory', remove_at_directory_admission)
    child = (
        "import pathlib,time\n"
        "root=pathlib.Path.cwd();(root/'transient').mkdir()\n"
        "until=time.monotonic()+5\n"
        "while not (root/'remove-now').exists():\n"
        " if time.monotonic()>=until: raise RuntimeError('No removal admission')\n"
        " time.sleep(.01)\n"
        "(root/'transient').rmdir()\n"
        "(root/'removed.pending').write_bytes(b'removed')\n"
        "(root/'removed.pending').replace(root/'removed')\n"
        "print('retired')\n"
    )
    result = calibre._run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', child],
        tmp_path, time.monotonic() + 10, environment=calibre._environment(tmp_path, tmp_path))
    assert observed == [('The project directory does not exist.',)]
    assert result == (b'retired\r\n' if os.name == 'nt' else b'retired\n', False)
    assert original.read_bytes() == b'original bytes remain owned'
    assert removed.read_bytes() == b'removed' and not transient.exists()


def test_completed_child_receives_a_fresh_strict_staging_audit(tmp_path, monkeypatch):
    """Publish after the last live scan; the real post-exit scan must refuse."""
    gate, late = tmp_path / 'publish-now', tmp_path / 'late-output'
    process = {}
    real_launch, real_usage = subprocess.Popen, calibre._stage_usage
    observed = []

    def launch(*args, **options):
        selected = real_launch(*args, **options)
        process.update(owner=selected, stdout=options['stdout'], stderr=options['stderr'])
        return selected

    def release_after_live_scan(stage, maximum, deadline, *, live=False):
        observed.append((live, process.get('owner').returncode if process else None))
        real_usage(stage, maximum, deadline, live=live)
        if live and not gate.exists():
            assert not late.exists()
            gate.write_bytes(b'publish')
            assert process['owner'].wait(timeout=5) == 0
            assert late.read_bytes() == b'x' * 4096

    monkeypatch.setattr(subprocess, 'Popen', launch)
    monkeypatch.setattr(calibre, '_stage_usage', release_after_live_scan)
    child = (
        "import pathlib,time\n"
        "root=pathlib.Path.cwd();until=time.monotonic()+5\n"
        "while not (root/'publish-now').exists():\n"
        " if time.monotonic()>=until: raise RuntimeError('No publication admission')\n"
        " time.sleep(.01)\n"
        "(root/'late-output').write_bytes(b'x'*4096)\n"
    )
    with pytest.raises(ConversionError, match='Calibre staging exceeds its byte budget'):
        calibre._run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', child],
            tmp_path, time.monotonic() + 10, environment=calibre._environment(tmp_path, tmp_path),
            stage_limit=1024)
    assert observed[0] == (False, None) and observed[-1] == (False, 0)
    assert process['owner'].poll() == 0
    assert process['stdout'].closed and process['stderr'].closed
    assert late.read_bytes() == b'x' * 4096


def test_strict_staging_preflight_still_refuses_before_native_launch(tmp_path, monkeypatch):
    (tmp_path / 'already-oversized').write_bytes(b'x' * 4096)
    monkeypatch.setattr(subprocess, 'Popen',
                        lambda *args, **options: pytest.fail('Invalid staging launched native code.'))
    with pytest.raises(ConversionError, match='Calibre staging exceeds its byte budget'):
        calibre._run([sys.executable, '-I', '-B', '-c', 'raise AssertionError()'],
            tmp_path, time.monotonic() + 10, environment=calibre._environment(tmp_path, tmp_path),
            stage_limit=1024)
    assert (tmp_path / 'already-oversized').read_bytes() == b'x' * 4096


@pytest.mark.parametrize('kind', ['missing', 'reappeared', 'file', 'permission', 'other-value'])
def test_live_staging_normalizes_only_fresh_confirmed_child_absence(tmp_path, monkeypatch, kind):
    from carr_library.conversion import office

    transient = tmp_path / 'transient'
    transient.mkdir()
    original = tmp_path / 'retained-source'
    original.write_bytes(b'owned')
    real_directory = office.checked_directory
    failures = []

    def change_at_admission(path, **options):
        if Path(path) != transient or failures:
            return real_directory(path, **options)
        assert transient.is_dir()
        if kind == 'permission':
            error = PermissionError('The existing directory cannot be inspected.')
        elif kind == 'other-value':
            error = ValueError('A different path admission failure.')
        else:
            transient.rmdir()
            try:
                real_directory(path, **options)
            except ValueError as caught:
                error = caught
            else:
                pytest.fail('A removed real directory was admitted.')
            if kind == 'reappeared':
                transient.mkdir()
            elif kind == 'file':
                transient.write_bytes(b'occupied')
        failures.append(error)
        raise error

    monkeypatch.setattr(office, 'checked_directory', change_at_admission)
    if kind == 'missing':
        calibre._stage_usage(tmp_path, 1024, time.monotonic() + 10, live=True)
        assert not transient.exists()
    else:
        with pytest.raises(PermissionError if kind == 'permission' else ValueError) as captured:
            calibre._stage_usage(tmp_path, 1024, time.monotonic() + 10, live=True)
        assert captured.value is failures[0]
        assert transient.is_file() if kind == 'file' else transient.is_dir()
    assert len(failures) == 1
    assert original.read_bytes() == b'owned'


@pytest.mark.parametrize('kind', ['bytes', 'entries', 'aliased-stage'])
def test_running_child_staging_keeps_all_existing_inventory_budgets(tmp_path, monkeypatch, kind):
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
        calibre._stage_usage(stage, maximum, time.monotonic() + 10, live=True)
    assert (stage / 'owned').read_bytes() == b'1234'


def test_actual_chm_native_copy_allows_exclusive_windows_open_with_parent_lease_held(tmp_path, monkeypatch):
    """A real child tests CHMLib's open contract, not a synthetic CHM decoder."""
    from carr_library.conversion import service, worker
    path = installed(tmp_path)
    source, output = tmp_path / 'original.chm', tmp_path / 'reading'
    source.write_bytes(header('.chm'))
    original, source_identity = source.read_bytes(), file_identity(regular_file(source))
    output.mkdir()
    real_run = calibre._run
    observed, native_paths = [], []

    child = r"""
import ctypes, hashlib, os, pathlib, sys
native, held, target = (pathlib.Path(value) for value in sys.argv[1:4])
expected = sys.argv[4]
if os.name == 'nt':
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileA
    create.argtypes = (wintypes.LPCSTR, wintypes.DWORD, wintypes.DWORD,
                       ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = (wintypes.HANDLE,), wintypes.BOOL
    read = kernel.ReadFile
    read.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                     ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)
    read.restype = wintypes.BOOL
    invalid = ctypes.c_void_p(-1).value
    first = create(str(held).encode('mbcs'), 0x80000000, 0, None, 3, 0x80, None)
    error = ctypes.get_last_error()
    if first != invalid:
        close(first)
        raise AssertionError('The original source snapshot lease was released.')
    assert error == 32, error
    handle = create(str(native).encode('mbcs'), 0x80000000, 0, None, 3, 0x80, None)
    if handle == invalid:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buffer, count = ctypes.create_string_buffer(4096), wintypes.DWORD()
        assert read(handle, buffer, len(buffer), ctypes.byref(count), None)
        raw = buffer.raw[:count.value]
        assert hashlib.sha256(raw).hexdigest() == expected
    finally:
        assert close(handle)
else:
    assert hashlib.sha256(native.read_bytes()).hexdigest() == expected
    assert held.read_bytes() == native.read_bytes()
target.write_text('Owned native-copy reading result.', encoding='utf-8')
print('exclusive-copy-ok')
"""

    def invoke(message, **options):
        observed.append(message)
        return worker.convert_request(message)

    def run(args, stage, deadline, **options):
        if args[1] == '--version':
            return b'ebook-convert (calibre 9.19.0)\n', False
        native, held = Path(args[1]), Path(observed[-1]['source'])
        assert native == held.parent / 'calibre-private/source.chm'
        assert native != held and native.read_bytes() == original
        assert native.stat().st_ino != held.stat().st_ino
        assert native.stat().st_nlink == held.stat().st_nlink == 1
        assert options['stage_limit'] == (2 * ConversionBudget().max_source_bytes
                                        + ConversionBudget().max_text_bytes + calibre.PRIVATE_BYTES)
        native_paths.append(native)
        result = real_run([sys.executable, '-I', '-B', '-c', child, native, held, args[2],
                           sha256(original).hexdigest()], stage, deadline, **options)
        assert result == (b'exclusive-copy-ok\r\n' if os.name == 'nt' else b'exclusive-copy-ok\n', False)
        return b'', False

    monkeypatch.setattr(service, '_invoke', invoke)
    monkeypatch.setattr(calibre, '_run', run)
    result = ConversionService(output, input_roots=(source,), calibre=path).extract(source, 'reading.txt')
    assert result.path.read_text('utf-8') == 'Owned native-copy reading result.'
    assert result.report['source_sha256'] == sha256(original).hexdigest()
    assert result.report['original_modified'] is False and result.report['verified_for_quotation'] is False
    assert source.read_bytes() == original and file_identity(regular_file(source)) == source_identity
    assert len(observed) == len(native_paths) == 1 and not native_paths[0].exists()
    assert sorted(item.name for item in output.iterdir()) == ['reading.txt', result.report_path.name]


@pytest.mark.parametrize('change', ['bytes', 'replacement', 'hardlink'])
def test_chm_native_copy_postflight_refuses_changes_without_publishing_reading(tmp_path, monkeypatch, change):
    from carr_library.conversion import service, worker
    path = installed(tmp_path)
    source, output = tmp_path / 'original.chm', tmp_path / 'reading'
    source.write_bytes(header('.chm'))
    original = source.read_bytes()
    output.mkdir()
    reached = []

    def run(args, stage, deadline, **options):
        if args[1] == '--version':
            return b'ebook-convert (calibre 9.19.0)\n', False
        native = Path(args[1])
        assert native.name == 'source.chm' and native.parent.name == 'calibre-private'
        assert native.read_bytes() == original
        if change == 'bytes':
            native.write_bytes(original[:-1] + b'x')
        elif change == 'replacement':
            replacement = native.with_name('replacement.chm')
            replacement.write_bytes(original)
            os.replace(replacement, native)
        else:
            os.link(native, native.with_name('alias.chm'))
        Path(args[2]).write_text('Do not publish this derivative.', encoding='utf-8')
        reached.append(native)
        return b'', False

    monkeypatch.setattr(calibre, '_run', run)
    monkeypatch.setattr(service, '_invoke', lambda message, **options: worker.convert_request(message))
    with pytest.raises((ValueError, RuntimeError), match='private CHM input'):
        ConversionService(output, input_roots=(source,), calibre=path).extract(source, 'reading.txt')
    assert len(reached) == 1 and not reached[0].exists()
    assert source.read_bytes() == original and list(output.iterdir()) == []


@pytest.mark.parametrize('change', ['different-verified-bytes', 'expired', 'preexisting-copy'])
def test_chm_copy_preflight_keeps_exact_verified_bytes_deadline_and_nonreplacement(tmp_path, change):
    source, private = tmp_path / 'source.chm', tmp_path / 'calibre-private'
    original = header('.chm')
    source.write_bytes(original)
    private.mkdir()
    data, deadline = original, time.monotonic() + 10
    if change == 'different-verified-bytes':
        data = original[:-1] + b'x'
    elif change == 'expired':
        deadline = time.monotonic() - 1
    else:
        (private / 'source.chm').write_bytes(b'Preserve preexisting private bytes.')
    with pytest.raises((OSError, ValueError, RuntimeError, TimeoutError)):
        calibre._chm_input(source, data, private, ConversionBudget(), deadline)
    assert source.read_bytes() == original
    if change == 'preexisting-copy':
        assert (private / 'source.chm').read_bytes() == b'Preserve preexisting private bytes.'
    elif change == 'expired':
        assert list(private.iterdir()) == []
