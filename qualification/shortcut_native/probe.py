"""Focused Windows acceptance for the unchanged Unicode shortcut creator.

This is a source-host qualification, not an application installation. It uses
the production _shortcut -> _run_owned -> JobProcess path with its unchanged
30-second budget, plus the existing standard-installer Unicode read-only reader.
It never executes the inert shortcut target and never resets machine caches.
"""
from __future__ import annotations

import argparse
import ast
import base64
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import platform
import re
import stat
import struct
import subprocess
import sys
import time

SOURCE = '129e52fc16df1382660f80e934ced8bdfb8f4670'
SOURCE_TREE = '1797bf011dbf84d268eeccc1d9af644f2f4d5f30'
REPOSITORY = 'Oleksii-debug/AudioTacticalFPS'
BRANCH = 'refs/heads/qualification/res14-shortcut-native-20261203'
CREATOR_SHA256 = '0418f4e1894561a8cda4b1e4320507ee3a8be721b2a44f4798ebf2c48bfc832b'
PINS = {
    "carr-library/src/carr_library/__init__.py": "e1c00d8eef35e3406c7bf4240adea8fd61a2793f",
    "carr-library/src/carr_library/audio/__init__.py": "fa4f87daacff1691f322fa3f67ea92bf0983dd50",
    "carr-library/src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "carr-library/src/carr_library/audio/cleanup.py": "f73a023a1078cce32138bfe0d8ba88076f40da4c",
    "carr-library/src/carr_library/audio/capture_types.py": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "carr-library/tests/conftest.py": "2251b28b216497cf8a4b31a0bbef50d3c09ae58e",
    "carr-library/pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "carr-library/packaging/setup_local_native.py": "e954d0e3b0e63fcf422a698c681872c0b6c329f6",
    "carr-library/tests/packaging/test_local_native_setup.py": "7719d2c79554d8adda0d3e78f7684e381f4c8d95",
    "carr-library/tests/packaging/test_local_native_handoff.py": "7dd4d81b092803f378b9347e293815ace668023a",
    "carr-library/scripts/windows_standard_installer_smoke.py": "f7ad5d260eb4c30809cbcb536094c13cc7b4c023",
    "carr-library/scripts/ci_check.py": "5dc6c08d9903be0b5523982cd8291008e7acea3a"
}
MAX_REPORT = 512 * 1024
LOG_TAIL = 16 * 1024
REPORT_NAMES = ('source-admission.json', 'source-tests.json', 'native-shortcut.json')
EXPECTED_SUITES = {
    'tests/packaging/test_local_native_setup.py': 50,
    'tests/packaging/test_local_native_handoff.py': 31,
}


class QualificationFailure(RuntimeError):
    """A fixed reason emitted by this trusted qualification controller only."""


def require(condition, message):
    if not condition:
        raise QualificationFailure(message)


def identity(info):
    return info.st_dev, info.st_ino


def regular(path, *, directory=False, system_file=False):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode)
            and not (getattr(info, 'st_file_attributes', 0)
                     & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)),
            'A qualification path is linked or reparsed.')
    require(stat.S_ISDIR(info.st_mode) if directory else
            stat.S_ISREG(info.st_mode) and (system_file or info.st_nlink == 1),
            'A qualification path has the wrong type.')
    return info


def read(path, limit, *, system_file=False):
    before = regular(path, system_file=system_file)
    require(0 <= before.st_size <= limit, 'A qualification input exceeds its byte limit.')
    stamp = lambda item: (item.st_dev, item.st_ino, item.st_size,
                          item.st_mtime_ns, item.st_ctime_ns, item.st_nlink)
    with path.open('rb') as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), 'Input changed before reading.')
        raw = stream.read(before.st_size + 1)
        require(len(raw) == before.st_size
                and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(regular(path, system_file=system_file)) == stamp(before), 'Input changed while reading.')
    return raw


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def git(root, *arguments):
    environment = dict(os.environ)
    environment.update(GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0',
                       GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='protocol.allow',
                       GIT_CONFIG_VALUE_0='never')
    result = subprocess.run(['git', '-C', str(root), *arguments],
                            capture_output=True, timeout=15, env=environment)
    require(result.returncode == 0, 'A local Git identity check failed.')
    require(len(result.stdout) <= 1024 * 1024 and len(result.stderr) <= 65536,
            'Git identity output exceeded its budget.')
    return result.stdout.decode('utf-8', errors='strict').strip()


def source_identity(root):
    require(git(root, 'rev-parse', 'HEAD') == SOURCE, 'Source commit differs.')
    require(git(root, 'rev-parse', 'HEAD^{tree}') == SOURCE_TREE, 'Source tree differs.')
    require(git(root, 'status', '--porcelain', '--untracked-files=no') == '',
            'Tracked source is modified.')
    records = {}
    for relative, expected in PINS.items():
        raw = read(root / relative, 2 * 1024 * 1024)
        require(git_blob(raw) == expected, 'A pinned source file differs: ' + relative)
        if relative.endswith('.py'):
            compile(raw, str(root / relative), 'exec')
        records[relative] = {'git_blob': expected, 'bytes': len(raw), 'sha256': digest(raw)}
    return {'source_commit': SOURCE, 'source_tree': SOURCE_TREE,
            'tracked_checkout_clean': True, 'files': records}


def report_directory(value, *, fresh=False):
    runner_temp = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    directory = Path(value).absolute()
    require(directory.parent.resolve(strict=True) == runner_temp,
            'Reports must occupy one direct child of the runner temporary directory.')
    regular(runner_temp, directory=True)
    if fresh:
        directory.mkdir(exist_ok=False)
    regular(directory, directory=True)
    return directory.resolve(strict=True)


def write_report(folder, name, value):
    require(name in REPORT_NAMES, 'Unexpected report name.')
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + '\n').encode('utf-8')
    require(len(raw) <= MAX_REPORT, 'The primary report exceeds its byte limit.')
    with (folder / name).open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'report': name, 'status': value.get('status'),
                      'bytes': len(raw), 'sha256': digest(raw)}, sort_keys=True), flush=True)


def exception_fields(error):
    value = {'exception_type': type(error).__name__}
    if type(error) is QualificationFailure and len(error.args) == 1 and type(error.args[0]) is str:
        # Only our fixed admission/assertion reasons are public text. Never
        # stringify a process/OS exception or its potentially encoded argv.
        value['qualification_reason'] = error.args[0][:512]
        value['qualification_reason_truncated'] = len(error.args[0]) > 512
    for name in ('returncode', 'errno', 'winerror'):
        number = getattr(error, name, None)
        if type(number) is int:
            value[name] = number
    return value


def environment_record():
    return {'python': sys.version, 'python_executable': sys.executable,
            'platform': sys.platform, 'windows': platform.win32_ver(),
            'pointer_bits': struct.calcsize('P') * 8,
            'process_isolation': 'actual production Windows JobProcess',
            'network_boundary': 'normal runner; no WFP or OS network-denial claim',
            'source_host_not_installed_application': True}


def admit(args):
    folder = report_directory(args.report_dir, fresh=True)
    record = {'schema': 'res14-shortcut-source/1', 'status': 'FAIL',
              'source_commit': SOURCE, 'source_tree': SOURCE_TREE}
    try:
        require(os.name == 'nt' and sys.version_info[:3] == (3, 11, 9)
                and struct.calcsize('P') == 8, 'Expected hosted x64 CPython 3.11.9.')
        require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY
                and os.environ.get('GITHUB_REF') == BRANCH
                and os.environ.get('GITHUB_EVENT_NAME') == 'push',
                'Unexpected repository or qualification event.')
        controller = Path(__file__).resolve().parents[2]
        require(git(controller, 'rev-parse', 'HEAD') == os.environ['GITHUB_SHA'],
                'The controller checkout is not the triggering commit.')
        require(git(controller, 'status', '--porcelain', '--untracked-files=no') == '',
                'The controller tracked checkout is modified.')
        raw = read(Path(__file__).resolve(), 128 * 1024)
        record.update(source_identity(Path(args.source_root).resolve(strict=True)))
        record.update(controller_commit=os.environ['GITHUB_SHA'],
                      controller_tree=git(controller, 'rev-parse', 'HEAD^{tree}'),
                      driver={'git_blob': git_blob(raw), 'sha256': digest(raw), 'bytes': len(raw)},
                      environment=environment_record(), status='PASS')
        return 0
    except Exception as error:
        record.update(exception_fields(error))
        return 1
    finally:
        write_report(folder, 'source-admission.json', record)


def source_tests(args):
    folder = report_directory(args.report_dir)
    record = {'schema': 'res14-shortcut-source-tests/1', 'status': 'FAIL',
              'source_commit': SOURCE, 'source_tree': SOURCE_TREE}
    try:
        admission = json.loads(read(folder / 'source-admission.json', MAX_REPORT))
        require(admission.get('status') == 'PASS', 'Source admission did not pass.')
        raw = read(folder / 'source-tests.log', 24 * 1024 * 1024)
        text = raw.decode('utf-8-sig', errors='strict')
        matches = re.findall(
            r'^PASS: (tests/packaging/[^:\r\n]+): junit_passed=(\d+), failed=0, '
            r'skipped=0, pytest_exit=0, elapsed_seconds=([0-9.]+)\r?$', text, re.MULTILINE)
        observed = {name: int(passed) for name, passed, _elapsed in matches}
        require(len(matches) == len(EXPECTED_SUITES) and observed == EXPECTED_SUITES,
                'Both complete source modules must pass with their exact case counts.')
        require('Required suites complete: 2; passed=2; failed=0' in text
                and not re.search(r'^FAIL:', text, re.MULTILINE),
                'The canonical source runner did not complete successfully.')
        source_identity(Path(args.source_root).resolve(strict=True))
        record.update(status='PASS', suites=observed, passed=sum(observed.values()),
                      failed=0, skipped=0,
                      primary_log={'bytes': len(raw), 'sha256': digest(raw)})
        return 0
    except Exception as error:
        record.update(exception_fields(error))
        return 1
    finally:
        write_report(folder, 'source-tests.json', record)


class BoundedCapture(io.StringIO):
    def __init__(self, limit):
        super().__init__()
        self.limit = limit
        self.used = 0

    def write(self, value):
        self.used += len(value.encode('utf-8'))
        require(self.used <= self.limit, 'Captured process output exceeds its byte limit.')
        return super().write(value)


@contextmanager
def appdata(folder):
    previous = os.environ.get('APPDATA')
    os.environ['APPDATA'] = str(folder)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop('APPDATA', None)
        else:
            os.environ['APPDATA'] = previous


def captured_text(stream):
    raw = stream.getvalue().encode('utf-8')
    return {'bytes': len(raw), 'sha256': digest(raw)}


def owned_log(setup, work, work_identity, tokens, name):
    result = {'status': 'NOT_CAPTURED', 'relative_path': name}
    if len(tokens) != 1:
        return result
    try:
        require(identity(regular(work, directory=True)) == work_identity,
                'The owned log directory was replaced.')
        raw = setup._read(work / name, setup.MAX_LOG, owned_identity=tokens[0])
        require(identity(regular(work, directory=True)) == work_identity,
                'The owned log directory changed while reading.')
        tail = raw[-LOG_TAIL:]
        return {'status': 'CAPTURED', 'relative_path': name, 'bytes': len(raw),
                'sha256': digest(raw), 'tail_bytes': len(tail),
                'tail_truncated': len(tail) != len(raw),
                'tail_base64': base64.b64encode(tail).decode('ascii')}
    except Exception as error:
        return dict(status='UNAVAILABLE', relative_path=name, **exception_fields(error))


def diagnostic_records(stream):
    text = stream.getvalue()
    if not text:
        return []
    result = []
    for line in text.splitlines():
        value = json.loads(line)
        require(type(value) is dict and value.get('schema') == 'res14-shortcut-failure/1',
                'Unexpected diagnostic output.')
        result.append(value)
    require(len(result) <= 1, 'Unexpected diagnostic count.')
    return result


def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def native_reader(source):
    raw = read(source / 'carr-library/scripts/windows_standard_installer_smoke.py', 512 * 1024)
    require(git_blob(raw) == PINS['carr-library/scripts/windows_standard_installer_smoke.py'],
            'The reused Unicode reader source differs.')
    found = [node.value for node in ast.parse(raw).body if isinstance(node, ast.Assign)
             and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
             and node.targets[0].id == 'UNICODE_SHORTCUTS_SCRIPT']
    require(len(found) == 1, 'The Unicode reader constant is not unique.')
    script = ast.literal_eval(found[0])
    require(type(script) is str and script.count('$values=@{}\n') == 1,
            'The Unicode reader boundary differs.')
    # Only its original three-link enumeration is replaced with one admitted
    # versioned link. The complete read-only C# ABI remains byte-identical.
    prefix = script.split('$values=@{}\n', 1)[0]
    require(prefix.startswith('param([string]$Folder,[string]$Output)\n')
            and prefix.endswith("'@\n"), 'The Unicode reader prefix differs.')
    return prefix


def check_saved_target(setup, run_owned, source, case, published, target_file):
    prefix = native_reader(source)
    output = case / 'readback.json'
    script = (prefix + '$Folder=' + quote(published.parent) + '\n'
              + '$Output=' + quote(output) + '\n'
              + '$values=@{target=[ShortcutTarget]::Read((Join-Path $Folder '
              + quote(published.name) + '))}\n'
              + '$values | ConvertTo-Json | Set-Content -Encoding utf8 $Output\n')
    command = [Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe',
               '-NoProfile', '-NonInteractive', '-Sta', '-EncodedCommand',
               base64.b64encode(script.encode('utf-16-le')).decode('ascii')]
    tokens, started = [], time.monotonic()
    case_identity = identity(regular(case, directory=True))
    before = setup._read(published, 1024 * 1024)
    stdout, stderr = BoundedCapture(12 * 1024 * 1024), BoundedCapture(65536)
    result = {'status': 'FAIL', 'timeout_seconds': 30, 'operation': 'read-only Unicode link target',
              'reader_prefix_sha256': digest(prefix.encode('utf-8'))}
    try:
        with redirect_stdout(stdout), redirect_stderr(stderr):
            run_owned(command, cwd=case, log=case / 'readback.log', timeout=30,
                      on_log_open=tokens.append)
        value = json.loads(setup._read(output, 65536).decode('utf-8-sig'))
        require(type(value) is dict and set(value) == {'target'}
                and type(value['target']) is str, 'Saved target report differs.')
        actual = Path(value['target'])
        require(actual.is_absolute() and str(actual).casefold() == str(target_file).casefold()
                and actual.samefile(target_file), 'Saved link targets a different file.')
        require(setup._read(published, 1024 * 1024) == before,
                'Read-only verification changed the shortcut.')
        require(not stderr.getvalue(), 'The read-only verifier emitted an unexpected Python diagnostic.')
        result.update(status='PASS', exact_target=value['target'], samefile=True,
                      shortcut_unchanged=True, target_executed=False)
    except Exception as error:
        result.update(exception_fields(error))
        raise
    finally:
        result.update(elapsed_seconds=round(time.monotonic() - started, 6),
                      raw_log=owned_log(setup, case, case_identity, tokens, 'readback.log'),
                      streamed_stdout=captured_text(stdout), streamed_stderr=captured_text(stderr))
        # The caller retains this result even if the real child fails.
        case_results = getattr(setup, '_qualification_case_results')
        case_results['saved_target_readback'] = result
    require(result['raw_log']['status'] == 'CAPTURED', 'The real readback log was not captured.')


def shortcut_case(setup, original_run, source, work_root, name, collision):
    case = work_root / name
    case.mkdir()
    target = case / "Українська програма Ω 'target'"
    target.mkdir()
    target_file = target / 'ResearchLibrary.cmd'
    inert_target = b'PUBLIC INERT QUALIFICATION TARGET; NEVER EXECUTED\r\n'
    target_file.write_bytes(inert_target)
    roaming = case / "Профіль Ω 'roaming'"
    roaming.mkdir()
    work = case / 'owned-process-log'
    work.mkdir()
    folder = roaming / 'Microsoft/Windows/Start Menu/Programs'
    published = folder / ('Резонанс — Resonance (' + SOURCE[:12] + ').lnk')
    foreign = b'FOREIGN DESTINATION MUST REMAIN BYTE-IDENTICAL\r\n'
    if collision == 'before':
        folder.mkdir(parents=True)
        with published.open('xb') as stream:
            stream.write(foreign)
    result = {'case': name, 'status': 'FAIL', 'collision': collision,
              'source_commit': SOURCE, 'target_executed': False,
              'creator_calls': [], 'saved_target_readback': {'status': 'NOT_RUN'}}
    setup._qualification_case_results = result
    stdout, stderr = BoundedCapture(12 * 1024 * 1024), BoundedCapture(128 * 1024)
    started = time.monotonic()
    work_identity = identity(regular(work, directory=True))
    native_bytes = []

    def observe(command, **options):
        require(collision != 'before', 'Existing destination reached native creation.')
        require(len(result['creator_calls']) == 0, 'The creator was retried.')
        require(set(options) == {'cwd', 'log', 'timeout', 'on_log_open'}
                and options['cwd'] == target and options['log'] == work / 'shortcut.log'
                and options['timeout'] == 30, 'Production owned-process options differ.')
        powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        require(len(command) == 6 and Path(command[0]) == powershell
                and list(command[1:5]) == ['-NoProfile', '-NonInteractive', '-Sta', '-EncodedCommand'],
                'Production native command differs.')
        temporary, = tuple(folder.glob('.resonance-shortcut-*.lnk'))
        expected_script = (setup.UNICODE_SHORTCUT_CREATOR + '[ResonanceShortcut]::Create('
                           + quote(temporary) + ', ' + quote(target_file) + ', ' + quote(target) + ')')
        require(base64.b64decode(command[-1], validate=True).decode('utf-16-le') == expected_script,
                'Production Unicode command does not match the exact owned paths.')
        # Observe the production callback's retained list without replacing the
        # callback or any argv/cwd/env/timeout/log argument passed to _run_owned.
        tokens = getattr(options['on_log_open'], '__self__', None)
        require(type(tokens) is list and not tokens, 'Production log ownership callback differs.')
        observed = {'program': str(powershell), 'timeout_seconds': 30,
                    'encoded_script_sha256': digest(expected_script.encode('utf-16-le')),
                    'delegated_unchanged': True, 'status': 'FAIL'}
        result['creator_calls'].append(observed)
        child_started = time.monotonic()
        try:
            returned = original_run(command, **options)
            require(returned is None, 'Production owned-process return contract differs.')
            raw = setup._read(temporary, 1024 * 1024)
            require(raw, 'Native creation produced an empty shortcut.')
            native_bytes.append(raw)
            observed.update(status='PASS', returned_after_production_cleanup=True,
                            native_shortcut={'bytes': len(raw), 'sha256': digest(raw)},
                            creator_saved_target_and_working_directory_check='PASS')
            if collision == 'during':
                with published.open('xb') as stream:
                    stream.write(foreign)
            return returned
        except Exception as error:
            observed.update(exception_fields(error))
            raise
        finally:
            observed.update(elapsed_seconds=round(time.monotonic() - child_started, 6),
                            raw_log=owned_log(setup, work, work_identity, tokens, 'shortcut.log'))

    try:
        setup._run_owned = observe
        with appdata(roaming), redirect_stdout(stdout), redirect_stderr(stderr):
            answer = setup._shortcut(target, {'source_commit': SOURCE, 'bundled_launcher': False}, work)
        diagnostics = diagnostic_records(stderr)
        result['production_diagnostics'] = diagnostics
        require(not list(folder.glob('.resonance-shortcut-*.lnk')),
                'An owned native placeholder remains.')
        require(target_file.read_bytes() == inert_target, 'The inert target was changed.')
        if collision is None:
            require(answer == published and len(result['creator_calls']) == 1
                    and len(native_bytes) == 1 and not diagnostics,
                    'Cold Unicode shortcut creation failed.')
            raw = setup._read(published, 1024 * 1024)
            require(raw == native_bytes[0], 'Published link differs from the actual native result.')
            result.update(shortcut={'path': str(published), 'bytes': len(raw), 'sha256': digest(raw)},
                          native_to_published_bytes_equal=True)
            # This is a second, fresh, read-only COM object/process. It never
            # resolves the link or invokes its target.
            check_saved_target(setup, original_run, source, case, published, target_file)
        else:
            require(answer is None and setup._read(published, 65536) == foreign,
                    'A foreign destination was overwritten or falsely accepted.')
            require(set(item.name for item in folder.iterdir()) == {published.name},
                    'Collision cleanup left an unexpected link.')
            require(len(result['creator_calls']) == (1 if collision == 'during' else 0),
                    'Collision reached the wrong native phase.')
            if collision == 'during':
                require(len(diagnostics) == 1 and diagnostics[0]['stage'] == 'publish-no-replace'
                        and diagnostics[0]['exception_type'] == 'FileExistsError',
                        'Publication collision did not preserve its typed real failure.')
                raw_log = result['creator_calls'][0]['raw_log']
                observed_log = diagnostics[0]['log']
                require(observed_log.get('status') == raw_log.get('status') == 'CAPTURED',
                        'Collision diagnostics did not capture the owned native log.')
                for key in ('bytes', 'sha256', 'tail_bytes', 'tail_truncated', 'tail_base64'):
                    require(observed_log[key] == raw_log[key], 'Collision log identity differs.')
            else:
                require(not diagnostics and not (work / 'shortcut.log').exists(),
                        'Pre-existing collision unexpectedly ran or adopted a process log.')
            result.update(foreign_destination_preserved=True,
                          foreign_sha256=digest(foreign), owned_placeholder_removed=True)
        for call in result['creator_calls']:
            require(call['status'] == 'PASS' and call['raw_log']['status'] == 'CAPTURED',
                    'Actual native creation or its raw-log capture failed.')
        result['status'] = 'PASS'
        return result
    except Exception as error:
        result.update(exception_fields(error))
        if 'production_diagnostics' not in result:
            try:
                result['production_diagnostics'] = diagnostic_records(stderr)
            except Exception as diagnostic_error:
                result['diagnostic_capture'] = exception_fields(diagnostic_error)
        return result
    finally:
        setup._run_owned = original_run
        del setup._qualification_case_results
        result.update(elapsed_seconds=round(time.monotonic() - started, 6),
                      streamed_stdout=captured_text(stdout), streamed_stderr=captured_text(stderr))


def native(args):
    folder = report_directory(args.report_dir)
    source = Path(args.source_root).resolve(strict=True)
    record = {'schema': 'res14-native-shortcut/1', 'status': 'FAIL',
              'source_commit': SOURCE, 'source_tree': SOURCE_TREE,
              'original_owner_failure': {
                  'source_commit': '67094fafc0a0f7810b59f5e3246f0976d7be95f6',
                  'run_id': 47170775153, 'cause': 'NOT_CONFIRMED',
                  'no_timeout_or_COM_cause_inferred': True},
              'scope': {
                  'actual_windows': True, 'source_host_only': True,
                  'application_installation': 'NOT_RUN', 'model_inference': 'NOT_RUN',
                  'launcher_execution': 'NOT_RUN', 'user_start_menu': 'NOT_MODIFIED',
                  'cold_meaning': 'first creator call in this probe, fresh process and private APPDATA; machine caches not reset',
                  'publication_collision': 'deliberately introduced after actual native creation',
                  'timeout_seconds_unchanged': 30},
              'cases': []}
    started = time.monotonic()
    try:
        require(os.name == 'nt' and sys.version_info[:3] == (3, 11, 9)
                and struct.calcsize('P') == 8, 'Expected actual hosted Windows x64 CPython 3.11.9.')
        require(json.loads(read(folder / 'source-tests.json', MAX_REPORT)).get('status') == 'PASS',
                'Both source modules must pass before native execution.')
        record['source_admission_before'] = source_identity(source)
        sys.path[:0] = [str(source / 'carr-library/src'), str(source / 'carr-library')]
        spec = importlib.util.spec_from_file_location(
            'qualified_local_native_setup', source / 'carr-library/packaging/setup_local_native.py')
        setup = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(setup)
        require(digest(setup.UNICODE_SHORTCUT_CREATOR.encode('utf-8')) == CREATOR_SHA256,
                'Production Unicode creator changed.')
        from carr_library.audio import windows_job
        require(Path(windows_job.__file__).resolve() ==
                source / 'carr-library/src/carr_library/audio/windows_job.py',
                'The real JobProcess did not originate in the admitted source.')
        powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        info = regular(powershell, system_file=True)
        record['native_host'] = {
            'powershell': str(powershell), 'bytes': info.st_size,
            'sha256': digest(read(powershell, 8 * 1024 * 1024, system_file=True)),
            'controller': environment_record(),
            'JobProcess_origin': str(windows_job.__file__),
            'creator_sha256': CREATOR_SHA256}
        work = folder / "native Ω 'owned'"
        work.mkdir(exist_ok=False)
        original_run = setup._run_owned
        for name, collision in (('cold-unicode', None), ('existing-destination', 'before'),
                                ('concurrent-destination', 'during')):
            result = shortcut_case(setup, original_run, source, work, name, collision)
            record['cases'].append(result)
            require(result['status'] == 'PASS', 'A focused native shortcut case failed.')
        record['source_admission_after'] = source_identity(source)
        record['status'] = 'PASS'
        return 0
    except Exception as error:
        record.update(exception_fields(error))
        return 1
    finally:
        record['elapsed_seconds'] = round(time.monotonic() - started, 6)
        write_report(folder, 'native-shortcut.json', record)


def emit(args):
    folder = report_directory(args.report_dir)
    observed = 0
    for name in REPORT_NAMES:
        path = folder / name
        if not os.path.lexists(path):
            print(json.dumps({'report': name, 'status': 'NOT_PRODUCED'}, sort_keys=True), flush=True)
            continue
        raw = read(path, MAX_REPORT)
        value = json.loads(raw)
        require(value.get('source_commit') == SOURCE and value.get('source_tree') == SOURCE_TREE,
                'The primary report source binding differs.')
        print('SHORTCUT_PRIMARY ' + json.dumps(
            {'name': name, 'bytes': len(raw), 'sha256': digest(raw),
             'status': value.get('status')}, sort_keys=True), flush=True)
        encoded = base64.b64encode(raw).decode('ascii')
        chunks = [encoded[index:index + 12000] for index in range(0, len(encoded), 12000)]
        for index, chunk in enumerate(chunks, 1):
            print('SHORTCUT_BASE64 ' + json.dumps(
                {'name': name, 'index': index, 'count': len(chunks), 'data': chunk},
                sort_keys=True), flush=True)
        observed += 1
    require(observed > 0, 'No primary qualification report was produced.')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('admit', 'source-tests', 'native', 'emit'))
    parser.add_argument('--source-root', required=True)
    parser.add_argument('--report-dir', required=True)
    args = parser.parse_args()
    return {'admit': admit, 'source-tests': source_tests, 'native': native, 'emit': emit}[args.mode](args)


if __name__ == '__main__':
    raise SystemExit(main())
