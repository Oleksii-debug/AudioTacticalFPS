"""Qualify actual production NeMo pack preparation and its unchanged adapter.

Complete Linux and Windows source gates precede the native stage. The actual
product preparer owns two resource updates and three signature observations;
this receiver never rewrites an executable or reseals a product manifest.
No application build, installation or private recording is involved.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import importlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
from types import SimpleNamespace
from uuid import uuid4

HERE = Path(__file__).resolve().parent
CONTROL = HERE.parents[1]
PRODUCT_COMMIT = 'ed90d8f11af6d85699eb199df44fd66e9212ff8a'
PRODUCT_TREE = '6e7af253bee6346a615c36d643c7455089bfd428'
PRODUCT_SOURCE = 'ed9db0759057b591854331c88e13ac1c802b4c69'
BOOTSTRAP = 'f0122ae5349f55ccf39137ca85961e230bfc2212'
SOURCE_PINS = {
    "carr-library/packaging/prepare_nemo_diarization.py": "bc3e69d40a380801d14dbb470006a7570abcd03a",
    "carr-library/packaging/nemo_utf8_pack.py": "31f6411febbe01eb2f2aa2740e4f3ec2e998fe89",
    "carr-library/scripts/nemo_utf8_manifest.py": "74c323150e3b8f044308236d175037866dd924b4",
    "carr-library/scripts/qualification/res07/native_diarization_probe.py": "fea0a8354f881c96510dd3f14ef1973eaee27b9e",
    "carr-library/scripts/qualification/res07/product_diarization_probe.py": "f5e57c69cdbbb23ebafd1ae90382f59d8ea343e4",
    "carr-library/src/carr_library/transcription_diarization.py": "d61dbfaf36d858cb53fb3ba35fdccad6c433333f",
    "carr-library/scripts/ci_check.py": "a2c674e1c1f1f80290f5a94578716a2f0a864d81",
    "carr-library/tests/packaging/test_nemo_utf8_manifest.py": "b930f0c681afa76d07435475c5689536bcc8fa47",
    "carr-library/tests/packaging/test_nemo_utf8_pack.py": "21f06965857c0d607234bb11d94461b31099d06b",
    "carr-library/tests/packaging/test_nemo_diarization_package.py": "53f5c3103f1444788e34f93a5fafc576480cc6b1",
}
REVIEWED_MODEL_CARD = dict(bytes=43239,
    sha256='5fe88ca4020d2ee134f806a0a02c52c19855b73047bc2e6f25b9171e1abeebfd')
REVIEWED_ORIGINAL_EXE = dict(bytes=1866752,
    sha256='f8e5ec31b3a171ec99e62b8ef87ef4e6cefab7edd09f29ddf1ad2ba19aecd46e')
PRIOR_PUBLIC_OBSERVATION = dict(source='277df095556bb301d578a1277a1205df15087159',
    run=47179551152, job=144514654969,
    evidence='8d10ee40cbb8e0addc9dd8b74e1420cc653a7108',
    scope='PRIOR_PUBLIC_ASSET_IDENTITY_ONLY; NOT_CURRENT_PRODUCT_QUALIFICATION')

SOURCE_PATHS = ('carr-library/src', 'carr-library/bootstrap', 'carr-library/scripts',
                'carr-library/tests', 'carr-library/packaging', 'carr-library/pyproject.toml')
SUITES = (
    'tests/packaging/test_nemo_utf8_manifest.py',
    'tests/packaging/test_nemo_utf8_pack.py',
    'tests/packaging/test_nemo_diarization_package.py',
)
# Reviewed expected inventories; actual collection and verdicts are still required.
FIXED_COUNTS = {
    'tests/packaging/test_nemo_utf8_manifest.py': 18,
    'tests/packaging/test_nemo_utf8_pack.py': 37,
    'tests/packaging/test_nemo_diarization_package.py': 30,
}
MAX_LOG = 16 * 1024**2
MAX_JSON = 4 * 1024**2
MAX_EVIDENCE = 64 * 1024**2
MAX_EVIDENCE_FILES = 256
VERDICT = re.compile(
    r'^(PASS|FAIL): (.+): junit_passed=([0-9]+), failed=([0-9]+), '
    r'skipped=([0-9]+), pytest_exit=(-?[0-9]+), elapsed_seconds=([0-9]+\.[0-9]{2})\r?$',
    re.MULTILINE)
UNICODE_COMPONENT = 'Українська-бібліотека-😀'
ALLOW_EVIDENCE = {'.json', '.txt', '.log', '.md', '.rttm', '.wav', '.srt', '.vtt', '.tsv', '.csv'}


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(primary, secondary, label):
    if primary is None:
        return secondary
    primary.add_note(label + ': ' + type(secondary).__name__ + ': ' + str(secondary))
    return primary


def error_record(error):
    row = dict(type=type(error).__name__, message=str(error),
               notes=list(getattr(error, '__notes__', ())))
    if hasattr(error, 'retained_resource_update'):
        row['retained_resource_update'] = error.retained_resource_update
        row['required_action'] = 'Terminate this diagnostic process; do not touch the retained target.'
    return row


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON field.')
        result[key] = value
    return result


def plain(path, *, directory=False):
    path = Path(path).absolute()
    require(path.resolve(strict=True) == path, 'Use canonical paths without aliases.')
    for current in (path, *path.parents):
        info = current.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'Links and reparse points are not admitted.')
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) if directory else
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            'Use an ordinary directory or independently owned file.')
    return path


def read_bytes(path, maximum):
    path = plain(path)
    before = path.stat()
    require(0 <= before.st_size <= maximum, 'File exceeds its finite allowance.')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size) ==
                (before.st_dev, before.st_ino, before.st_size), 'File changed before opening.')
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    final = path.stat()
    require(len(raw) == before.st_size and
            (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
            (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) ==
            (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns, final.st_ctime_ns),
            'File changed during observation.')
    return raw


def file_row(path, maximum):
    raw = read_bytes(path, maximum)
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())


def json_read(path):
    return json.loads(read_bytes(path, MAX_JSON).decode('utf-8'), object_pairs_hook=unique)


def write_raw(path, raw):
    path = Path(path)
    plain(path.parent, directory=True)
    primary = None
    stream = path.open('xb')
    try:
        require(stream.write(raw) == len(raw), 'Incomplete evidence write.')
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        primary = error
    finally:
        try:
            stream.close()
        except BaseException as error:
            primary = retain(primary, error, 'Evidence close also failed')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True,
                      indent=2, allow_nan=False) + '\n').encode('utf-8')
    require(len(raw) <= MAX_JSON, 'Evidence JSON exceeds its finite allowance.')
    write_raw(path, raw)


def git(root, *args):
    result = subprocess.run(['git', '--no-replace-objects', '-c', 'core.fsmonitor=false',
        '-C', str(root), *args], capture_output=True, timeout=30, check=True)
    require(len(result.stdout) <= 2 * 1024**2 and len(result.stderr) <= 65536,
            'Git identity output exceeds its bound.')
    return result.stdout.decode('utf-8').strip()


def blob(raw):
    return sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def checkout(root, expected):
    root = plain(root, directory=True)
    require(re.fullmatch('[0-9a-f]{40}', expected) is not None, 'Use a full immutable commit.')
    require(git(root, 'rev-parse', 'HEAD') == expected, 'Checkout identity changed.')
    require(not git(root, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored',
                    '--', *SOURCE_PATHS), 'Executable source contains changed or extra files.')
    return dict(commit=expected, tree=git(root, 'rev-parse', 'HEAD^{tree}'),
                source=git(root, 'rev-parse', 'HEAD:carr-library/src'),
                bootstrap=git(root, 'rev-parse', 'HEAD:carr-library/bootstrap'))


def checked_source(root, path):
    path = plain(path)
    relative = path.relative_to(root).as_posix()
    raw = read_bytes(path, MAX_JSON)
    require(git(root, 'rev-parse', 'HEAD:' + relative) == blob(raw),
            'Loaded source differs from its committed bytes: ' + relative)
    return dict(path=relative, bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob=blob(raw))


def identity(product, control_commit):
    require(sys.version_info[:3] == (3, 11, 18) and sys.maxsize > 2**32
            and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.utf8_mode,
            'Require isolated bytecode-free UTF-8 CPython3.11.18 x64.')
    require(sys.prefix != sys.base_prefix, 'Use the isolated third-party source-test environment.')
    for name in ('universal-research-library', 'carr-library'):
        require(not list(importlib.metadata.distributions(name=name)),
                'The application distribution must remain uninstalled.')
    selected = checkout(product, PRODUCT_COMMIT)
    require(selected == dict(commit=PRODUCT_COMMIT, tree=PRODUCT_TREE,
                source=PRODUCT_SOURCE, bootstrap=BOOTSTRAP), 'Unexpected fixed product identity.')
    control = checkout(CONTROL, control_commit)
    require(control['source'] == PRODUCT_SOURCE and control['bootstrap'] == BOOTSTRAP,
            'The diagnostic must preserve the selected product implementation.')
    product_files = {}
    for relative, expected in SOURCE_PINS.items():
        require(git(product, 'rev-parse', 'HEAD:' + relative) == expected
                and git(CONTROL, 'rev-parse', 'HEAD:' + relative) == expected,
                'A selected production helper, adapter, runner or full test module changed.')
        product_files[relative] = checked_source(product, product / relative)
        require(checked_source(CONTROL, CONTROL / relative) == product_files[relative],
                'Control and product source bytes differ.')
    files = {Path(__file__).resolve().relative_to(CONTROL).as_posix():
             checked_source(CONTROL, Path(__file__).resolve())}
    return dict(product=selected, control=control, helpers=files,
                product_files=product_files, platform=sys.platform,
                application_build_install='NOT_RUN', python=sys.version)


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def bind(product, control_commit):
    product = plain(product, directory=True)
    initial = identity(product, control_commit)
    require(not any(name == 'carr_library' or name.startswith('carr_library.')
                    for name in sys.modules), 'Bind product source before importing application modules.')
    qa = product / 'carr-library/scripts/qualification/res07'
    sys.path[:0] = [str(product / 'carr-library/src'), str(product / 'carr-library'), str(qa)]
    from carr_library.audio import capture_process
    from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
    native = importlib.import_module('native_diarization_probe')
    service = importlib.import_module('product_diarization_probe')
    utility = load_module(product / 'carr-library/scripts/nemo_utf8_manifest.py',
                          '_nemo_pack_qualification_utility')
    preparer = load_module(product / 'carr-library/packaging/prepare_nemo_diarization.py',
                           '_nemo_product_preparer')
    require(Path(preparer.__file__).resolve() ==
                product / 'carr-library/packaging/prepare_nemo_diarization.py'
            and Path(preparer.UTF8.__file__).resolve() ==
                product / 'carr-library/packaging/nemo_utf8_pack.py'
            and Path(preparer.UTF8.utility.__file__).resolve() ==
                product / 'carr-library/scripts/nemo_utf8_manifest.py',
            'The actual product preparer or owned native helper was substituted.')
    require(Path(native.__file__).resolve() == qa / 'native_diarization_probe.py'
            and Path(service.__file__).resolve() == qa / 'product_diarization_probe.py',
            'The fixed public observers were substituted.')
    for path in (Path(native.__file__), Path(service.__file__)):
        checked_source(product, path)
    return SimpleNamespace(product=product, control_commit=control_commit, initial=initial,
        capture=capture_process, budget=AudioBudget, pending=AudioCleanupPending,
        native=native, service=service, utility=utility, preparer=preparer)


def recheck(context):
    current = identity(context.product, context.control_commit)
    require(current == context.initial, 'Source changed while the observation was active.')
    roots = {'carr_library': context.product / 'carr-library/src/carr_library',
             'bootstrap': context.product / 'carr-library/bootstrap'}
    origins = {}
    for name, module in tuple(sys.modules.items()):
        package = next((p for p in roots if name == p or name.startswith(p + '.')), None)
        if package is None:
            continue
        filename = getattr(module, '__file__', None)
        if filename is None:
            expected = roots[package].joinpath(*name.split('.')[1:])
            paths = tuple(Path(p).resolve(strict=True) for p in getattr(module, '__path__', ()))
            require(paths == (expected,), 'A namespace originated outside the fixed product.')
            require(git(context.product, 'cat-file', '-t',
                        'HEAD:' + expected.relative_to(context.product).as_posix()) == 'tree',
                    'The namespace is outside committed source.')
            origins[name] = dict(namespace=expected.relative_to(context.product).as_posix())
        else:
            path = Path(filename).resolve(strict=True)
            require(path.is_relative_to(roots[package]), 'A foreign application module was imported.')
            origins[name] = checked_source(context.product, path)
    return dict(identity=current, loaded_origins=origins)


def owned_call(context, command, **kwargs):
    try:
        return context.capture.run_process(command, owned_tree=True, **kwargs)
    except context.pending as primary:
        owner = getattr(primary, 'cleanup_owner', None)
        if owner is None:
            raise
        # Retain every surrounding file/directory scope until actual settlement.
        while True:
            try:
                if owner.quiescent_event.is_set():
                    break
                context.capture.wait_for_cleanup(primary)
            except BaseException as later:
                retain(primary, later, 'Owned family cleanup also reported')
        raise


def run_record(context, command, evidence, stem, *, timeout, env=None, cwd=None):
    result = owned_call(context, [str(arg) for arg in command], env=env, cwd=cwd,
        allow_failure=True, budget=context.budget(timeout=timeout, max_log_bytes=MAX_LOG))
    row = dict(command=[str(arg) for arg in command], exit_code=result.returncode,
               elapsed_seconds=result.elapsed, owned_family_settled=True)
    for name, raw in (('stdout', result.stdout), ('stderr', result.stderr)):
        require(type(raw) is bytes and len(raw) <= MAX_LOG, 'Process output exceeds its bound.')
        path = Path(evidence) / (stem + '-' + name + '.log')
        write_raw(path, raw)
        row[name] = dict(path=path.name, bytes=len(raw), sha256=sha256(raw).hexdigest())
        print('NEMO_ORIGINAL_' + name.upper() + ' ' +
              json.dumps(dict(stem=stem, bytes=len(raw), sha256=sha256(raw).hexdigest(),
                              text=raw.decode('utf-8', 'backslashreplace')), ensure_ascii=True), flush=True)
    write_json(Path(evidence) / (stem + '-process.json'), row)
    return result, row


def parse_contracts(raw, code):
    require(code == 0, 'The complete source gate failed.')
    found = VERDICT.findall(raw.decode('utf-8', 'strict'))
    require(len(found) == len(SUITES), 'A complete source-module verdict is missing or duplicated.')
    result = []
    for status, suite, passed, failed, skipped, exited, seconds in found:
        p, f, s, e = map(int, (passed, failed, skipped, exited))
        require(status == 'PASS' and suite in SUITES and p > 0 and f == s == e == 0,
                'Every complete source module must pass without skips.')
        require(suite not in {row['suite'] for row in result}, 'Duplicate source-module verdict.')
        require(suite not in FIXED_COUNTS or p == FIXED_COUNTS[suite],
                'A fixed full-module test inventory changed.')
        result.append(dict(suite=suite, passed=p, failed=f, skipped=s, exit_code=e,
                           elapsed_seconds=float(seconds)))
    require({row['suite'] for row in result} == set(SUITES), 'The required source module set differs.')
    return result


def source_contracts(context, output):
    output = Path(output).absolute()
    plain(output.parent, directory=True)
    output.mkdir()
    report = dict(schema=1, kind='nemo-production-pack-source-contracts', status='FAIL',
                  identity_before=context.initial, suites=list(SUITES),
                  application_build_install='NOT_RUN', native_inference='NOT_RUN')
    primary = None
    try:
        command = [sys.executable, '-I', '-B', '-X', 'utf8',
                   context.product / 'carr-library/scripts/ci_check.py', '--jobs', '2', *SUITES]
        result, observation = run_record(context, command, output, 'source', timeout=1200,
                                         cwd=context.product / 'carr-library')
        report['process'] = observation
        report['modules'] = parse_contracts(result.stdout, result.returncode)
        report['passed'] = sum(row['passed'] for row in report['modules'])
        report['status'] = 'PASS'
    except BaseException as error:
        primary = error
    try:
        report['source_after'] = recheck(context)
    except BaseException as error:
        primary = retain(primary, error, 'Source revalidation also failed')
    if primary is not None:
        report.update(status='FAIL', error=error_record(primary))
    try:
        write_json(output / 'source-report.json', report)
    except BaseException as error:
        primary = retain(primary, error, 'Source report also failed')
    print('NEMO_SOURCE_REPORT ' + json.dumps(report, ensure_ascii=True), flush=True)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return report


def admit_source_report(path, context):
    report = json_read(path)
    require(report.get('schema') == 1 and report.get('kind') == 'nemo-production-pack-source-contracts'
            and report.get('status') == 'PASS'
            and report.get('identity_before') == context.initial
            and report.get('source_after', {}).get('identity') == context.initial
            and report.get('suites') == list(SUITES)
            and report.get('application_build_install') == 'NOT_RUN'
            and report.get('native_inference') == 'NOT_RUN',
            'Require the successful exact same-control complete source gate.')
    process = report.get('process', {})
    require(process.get('exit_code') == 0 and process.get('owned_family_settled') is True,
            'The source process did not settle successfully.')
    raw = read_bytes(Path(path).parent / 'source-stdout.log', MAX_LOG)
    require(process.get('stdout') == dict(path='source-stdout.log', bytes=len(raw),
                                         sha256=sha256(raw).hexdigest()),
            'The original source verdict log changed.')
    rows = parse_contracts(raw, process['exit_code'])
    require(rows == report.get('modules') and sum(r['passed'] for r in rows) == report.get('passed'),
            'The retained source summary differs from its original verdicts.')
    return dict(path=str(path), **file_row(path, MAX_JSON))


def native_system_directory():
    """Read the OS directory from the native API, never an environment override."""
    require(os.name == 'nt', 'Native system PowerShell requires Windows.')
    import ctypes as C
    from ctypes import wintypes as W
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [W.LPWSTR, W.UINT]
    kernel.GetSystemDirectoryW.restype = W.UINT
    buffer = C.create_unicode_buffer(32768)
    count = kernel.GetSystemDirectoryW(buffer, len(buffer))
    require(0 < count < len(buffer), 'Cannot identify the native system directory.')
    return plain(Path(buffer.value), directory=True)


def system_file_operands(info):
    return dict(device=info.st_dev, inode=info.st_ino, bytes=info.st_size,
        links=info.st_nlink, mode=info.st_mode,
        file_attributes=getattr(info, 'st_file_attributes', 0),
        mtime_ns=info.st_mtime_ns, ctime_ns=info.st_ctime_ns,
        regular=stat.S_ISREG(info.st_mode),
        general_owned_input_admissible=stat.S_ISREG(info.st_mode) and info.st_nlink == 1)


def powershell(context, script, values, evidence, stem):
    # Only this fixed OS executable may have normal Windows component hardlinks.
    # Models, source, copies and all other independent inputs still use plain().
    maximum = 16 * 1024**2
    primary, stream, result, process, before = None, None, None, None, None
    row = dict(schema=1, status='FAIL', authority='GetSystemDirectoryW',
               scope='FIXED_WINDOWS_SYSTEM_POWERSHELL_ONLY')
    executable = None
    try:
        system = native_system_directory()
        executable = system / 'WindowsPowerShell/v1.0/powershell.exe'
        before = executable.lstat()
        row.update(path=str(executable), observed_before=system_file_operands(before))
        plain(executable.parent, directory=True)
        require(executable.resolve(strict=True) == executable
                and stat.S_ISREG(before.st_mode) and before.st_nlink >= 1
                and not getattr(before, 'st_file_attributes', 0) & 0x400
                and 0 < before.st_size <= maximum,
                'The fixed native system executable is not an ordinary bounded file.')
        # The already source-bound utility opens with FILE_SHARE_READ only:
        # retain the actual OS image against writes/deletion until family exit.
        stream = context.utility._open_reader(executable)

        def snapshot():
            opened = os.fstat(stream.fileno())
            current = executable.lstat()
            stamp = lambda info: (info.st_dev, info.st_ino, info.st_size,
                                   info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)
            require(stamp(opened) == stamp(current) == stamp(before)
                    and stat.S_ISREG(current.st_mode)
                    and not getattr(current, 'st_file_attributes', 0) & 0x400,
                    'The fixed system executable identity changed.')
            plain(executable.parent, directory=True)
            stream.seek(0)
            raw = stream.read(maximum + 1)
            require(len(raw) == before.st_size
                    and stamp(os.fstat(stream.fileno())) == stamp(before)
                    and stamp(executable.lstat()) == stamp(before),
                    'The fixed system executable changed during observation.')
            return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())

        row['file_before'] = snapshot()
        environment = dict(os.environ, **values)
        removed = []
        # A pwsh -> Python -> Windows PowerShell launch otherwise inherits PS7
        # module paths. Let the actual Windows PowerShell construct its own
        # normal module path; do not modify the parent environment or policy.
        for key in tuple(environment):
            if key.upper() == 'PSMODULEPATH':
                value = environment.pop(key)
                raw_value = value.encode('utf-8')
                require(len(removed) < 8 and len(raw_value) <= 128 * 1024,
                        'Inherited PowerShell module-path evidence exceeds its bound.')
                removed.append(dict(name=key, value=value, bytes=len(raw_value),
                                    sha256=sha256(raw_value).hexdigest()))
        row['module_search_environment'] = dict(
            rule='REMOVE_CASE_INSENSITIVE_PSMODULEPATH_FROM_CHILD_ONLY',
            removed=removed, passed_to_child=False, parent_environment_changed=False)
        command = [executable, '-NoLogo', '-NoProfile', '-NonInteractive', '-Command',
            "$ErrorActionPreference='Stop';[Console]::OutputEncoding="
            "New-Object System.Text.UTF8Encoding($false);" + script]
        try:
            result, process = run_record(context, command, evidence, stem, timeout=30, env=environment)
        except BaseException as error:
            primary = error
        try:
            row['file_after'] = snapshot()
            row['observed_after'] = system_file_operands(executable.lstat())
            require(row['file_after'] == row['file_before'],
                    'The fixed system executable bytes changed during the owned command.')
        except BaseException as error:
            primary = retain(primary, error, 'System executable post-verification also failed')
    except BaseException as error:
        primary = retain(primary, error, 'System executable admission also failed')
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                primary = retain(primary, error, 'System executable reader close also failed')
        row['status'] = 'FAIL' if primary is not None else 'PASS'
        if primary is not None:
            row['error'] = error_record(primary)
        try:
            write_json(Path(evidence) / (stem + '-system-executable.json'), row)
            print('NEMO_SYSTEM_EXECUTABLE ' +
                  json.dumps(row, ensure_ascii=True, sort_keys=True), flush=True)
        except BaseException as error:
            primary = retain(primary, error, 'System executable evidence also failed')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    process['system_executable'] = row
    return result, process


def firewall_create(context, rule, executable, evidence, state):
    # Observe absence before the first mutation. A failed capability/permission
    # observation means no creation attempt and grants no isolation claim.
    lookup = (
        "$all=@(Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction Stop);"
        "if($all.Count -gt 10000){throw 'Firewall inventory exceeds the task bound'};"
        "$rows=@($all|Where-Object {$_.Name -ceq $env:NEMO_UTF8_RULE});"
        "if($rows.Count -ne 0){throw 'The exact new firewall name already exists'};"
        "@{absent=$true;name=$env:NEMO_UTF8_RULE}|ConvertTo-Json -Compress")
    values = {'NEMO_UTF8_RULE': rule, 'NEMO_UTF8_EXE': str(executable)}
    result, before = powershell(context, lookup, values, evidence, 'firewall-absence')
    if result.returncode:
        return dict(available=False, creation_attempted=False, absence_process=before,
                    reason='FIREWALL_CAPABILITY_OR_ABSENCE_NOT_OBSERVED')
    observed = json.loads(result.stdout.decode('utf-8-sig'), object_pairs_hook=unique)
    require(observed == dict(absent=True, name=rule), 'Exact firewall absence was not observed.')
    state['cleanup_required'] = True
    # From this point, even a partially failed creation must be checked/removed
    # under the recorded fresh name and the exact primary executable identity.
    script = (
        "New-NetFirewallRule -Name $env:NEMO_UTF8_RULE -DisplayName $env:NEMO_UTF8_RULE "
        "-Direction Outbound -Action Block -Program $env:NEMO_UTF8_EXE -Profile Any "
        "-Enabled True -ErrorAction Stop|Out-Null;"
        "@{created=$true;name=$env:NEMO_UTF8_RULE;program=$env:NEMO_UTF8_EXE}|ConvertTo-Json -Compress")
    result, process = powershell(context, script, values, evidence, 'firewall-create')
    if result.returncode == 0:
        row = json.loads(result.stdout.decode('utf-8-sig'), object_pairs_hook=unique)
        require(row == dict(created=True, name=rule, program=str(executable)),
                'The native firewall creation observation differs.')
    return dict(available=result.returncode == 0, creation_attempted=True,
                absence_process=before, process=process)


def firewall_remove(context, rule, executable, evidence):
    script = (
        "$all=@(Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction Stop);"
        "if($all.Count -gt 10000){throw 'Firewall inventory exceeds the task bound'};"
        "$rows=@($all|Where-Object {$_.Name -ceq $env:NEMO_UTF8_RULE});"
        "if($rows.Count -gt 1){throw 'Ambiguous exact task firewall name'};"
        "foreach($r in $rows){$p=$r|Get-NetFirewallApplicationFilter;"
        "$same=[string]::Equals([IO.Path]::GetFullPath([string]$p.Program),"
        "[IO.Path]::GetFullPath($env:NEMO_UTF8_EXE),[StringComparison]::OrdinalIgnoreCase);"
        "if(!$same -or [string]$r.Direction -ne 'Outbound' "
        "-or [string]$r.Action -ne 'Block'){throw 'Exact task firewall ownership differs'};"
        "Remove-NetFirewallRule -Name $env:NEMO_UTF8_RULE -ErrorAction Stop};"
        "$after=@(Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction Stop);"
        "if($after.Count -gt 10000){throw 'Firewall inventory exceeds the task bound'};"
        "$left=@($after|Where-Object {$_.Name -ceq $env:NEMO_UTF8_RULE});"
        "if($left.Count -ne 0){throw 'Exact task firewall rule remains'};"
        "@{absent=$true;name=$env:NEMO_UTF8_RULE}|ConvertTo-Json -Compress")
    result, process = powershell(context, script,
        {'NEMO_UTF8_RULE': rule, 'NEMO_UTF8_EXE': str(executable)}, evidence, 'firewall-remove')
    require(result.returncode == 0, 'Exact task-owned firewall cleanup failed.')
    row = json.loads(result.stdout.decode('utf-8-sig'), object_pairs_hook=unique)
    require(row == dict(absent=True, name=rule), 'Firewall absence was not observed.')
    return dict(observed=row, process=process)


def diagnostic_native(context, reviewed, pack, work, evidence):
    evidence.mkdir()
    run_dir = work / 'native-diagnostic'
    run_dir.mkdir()
    (run_dir / 'cache').mkdir()
    environment = {k: v for k, v in os.environ.items()
        if k.upper() in ('SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP', 'NUMBER_OF_PROCESSORS')}
    environment.update(PATH=str(reviewed.executable.parent),
        NEMO_SPEECH_MODEL_DIR=str(run_dir / 'cache'), HF_HUB_OFFLINE='1',
        HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1',
        OMP_NUM_THREADS='2', MKL_NUM_THREADS='2', OPENBLAS_NUM_THREADS='2')
    command = [reviewed.executable, 'diarize', pack / context.native.PCM_FILE,
        '--model', reviewed.model, '--backend', 'cpu', '--preset', 'v3-offline',
        '--no-batching', '--format', 'rttm', '--recording-id', context.native.RECORDING_ID]
    result, process = run_record(context, command, evidence, 'derived-native',
                                timeout=300, env=environment, cwd=run_dir)
    require(result.returncode == 0, 'The derived native diagnostic did not exit successfully.')
    score = context.native.admit_output(pack, evidence, result.stdout)
    return dict(process=process, score=score, quality_gate='NOT_DEFINED',
                runtime_identity='ACTUAL_PRODUCTION_PREPARED_UTF8_PACK', source_code_modified=False)


def copy_public_file(context, source, target, expected):
    require(type(expected) is dict and set(expected) == {'bytes', 'sha256'}
            and type(expected['bytes']) is int and 0 < expected['bytes'] <= context.native.MAX_FILE
            and type(expected['sha256']) is str
            and re.fullmatch('[0-9a-f]{64}', expected['sha256']),
            'A selected public file has no bounded exact identity.')
    plain(source)
    require(source.stat().st_size == expected['bytes']
            and context.native._digest(source) == expected['sha256'],
            'A selected public file differs before copying.')
    target.parent.mkdir(parents=True, exist_ok=True)
    context.service.publish_new(source, target)
    require(target.stat().st_size == expected['bytes']
            and context.native._digest(target) == expected['sha256']
            and source.stat().st_size == expected['bytes']
            and context.native._digest(source) == expected['sha256'],
            'The selected public file changed during its independent copy.')


def prepare_product_pack(context, original_pack, original_meta, candidate, evidence):
    """Invoke the actual source-bound production preparer without an API shim."""
    require(original_meta['files'][context.native.EXE] == REVIEWED_ORIGINAL_EXE,
            'The original executable differs from the independently qualified public asset.')
    require(original_meta['files'][context.preparer.MODEL_CARD] == REVIEWED_MODEL_CARD,
            'The exact previously observed public model card changed.')
    stage = candidate / 'Вхідні-активи-😀'
    stage.mkdir()
    names = sorted(name for name, row in original_meta['files'].items()
                   if row != {'kind': 'directory'}
                   and (name.startswith('runtime/') or name in (
                       context.native.MODEL_FILE, context.preparer.LICENSE,
                       context.preparer.MODEL_CARD)))
    require(context.native.EXE in names, 'The selected input stage omits the runtime.')
    for name in names:
        relative = context.native._relative(name)
        copy_public_file(context, original_pack / relative, stage / relative,
                         original_meta['files'][name])
    stage_before = context.native.inventory(stage)
    write_json(evidence / 'production-stage-before.json', stage_before)
    pack = candidate / 'Пакет-моделі-😀'
    # The real helper owns original/copy handles, resource update, signature
    # commands and private staging. No manifest or executable is edited here.
    started = time.monotonic()
    result = context.preparer.prepare(stage=stage,
        runtime_archive=original_pack / 'runtime.zip',
        reviewed_model_card_sha256=REVIEWED_MODEL_CARD['sha256'], output=pack,
        license_reviewed=True, assets_reviewed=True)
    elapsed = time.monotonic() - started
    require(type(result) is dict and result.get('status') == 'PREPARED'
            and result.get('output') == str(pack)
            and result.get('runtime_variant') == 'windows-utf8-manifest-v1'
            and result.get('native_resource_update') == 'TWO_MATCHING_COPIES_VERIFIED'
            and result.get('native_signature_observation') ==
                'ORIGINAL_AND_TWO_COPIES_NOT_SIGNED'
            and result.get('native_execution_by_preparer') == 'NOT_RUN'
            and result.get('product_adapter_execution') == 'NOT_RUN',
            'The production preparer did not return its complete observed result.')
    require(context.native.inventory(stage) == stage_before,
            'Production preparation changed the independent source stage.')
    manifest_path = pack / 'runtime-manifest.json'
    manifest_bytes = read_bytes(manifest_path, MAX_JSON)
    manifest_sha = sha256(manifest_bytes).hexdigest()
    require(result.get('manifest_sha256') == manifest_sha,
            'The production result differs from its published manifest.')
    reviewed = context.service.native.inspect_runtime(manifest_path,
                                                       expected_sha256=manifest_sha)
    reviewed.manifest.verify(require_complete=True, require_unlinked=True)
    manifest = json_read(manifest_path)
    receipt_path = pack / context.preparer.UTF8_RECEIPT
    receipt_bytes = read_bytes(receipt_path, MAX_JSON)
    derivation = json_read(receipt_path)
    expected_sources = dict(
        recipe_sha256=context.initial['product_files'][
            'carr-library/packaging/nemo_utf8_pack.py']['sha256'],
        manifest_helper_sha256=context.initial['product_files'][
            'carr-library/scripts/nemo_utf8_manifest.py']['sha256'])
    actual_exe = file_row(reviewed.executable, context.utility.MAX_PE_BYTES)
    require(type(derivation) is dict and type(derivation.get('schema')) is int
            and derivation['schema'] == 1
            and derivation.get('kind') == 'nemo-utf8-pack-derivation'
            and derivation.get('status') == 'DERIVED_ONLY'
            and derivation.get('sources') == expected_sources
            and derivation.get('original') == REVIEWED_ORIGINAL_EXE
            and derivation.get('derived') == actual_exe
            and actual_exe != REVIEWED_ORIGINAL_EXE
            and derivation.get('two_independent_copies_equal') is True
            and derivation.get('native_execution') == 'NOT_RUN'
            and derivation.get('unicode_model_path') == 'NOT_RUN',
            'The actual production derivation receipt is missing or inconsistent.')
    signatures = derivation.get('signatures', {})
    require(type(signatures) is dict
            and set(signatures) == {'observer', 'original', 'first', 'second'}
            and signatures['observer'].get('authority') ==
                'NATIVE_SYSTEM_POWERSHELL_AUTHENTICODE',
            'The actual production signature observer is missing.')
    for name in ('original', 'first', 'second'):
        row = signatures[name]
        require(type(row) is dict and set(row) == {
                    'status', 'signer_present', 'timestamp_present', 'signature_type'}
                and row['status'] == 'NotSigned' and row['signer_present'] is False
                and row['timestamp_present'] is False and type(row['signature_type']) is str,
                'All three actual native signature observations must be NotSigned.')
    preparation_path = pack / 'provenance/preparation.json'
    preparation_bytes = read_bytes(preparation_path, MAX_JSON)
    preparation = json_read(preparation_path)
    binding = dict(receipt=context.preparer.UTF8_RECEIPT,
        sha256=sha256(receipt_bytes).hexdigest(), original=REVIEWED_ORIGINAL_EXE,
        derived=actual_exe)
    stage_files = {name: row['sha256'] for name, row in stage_before.items()
                   if row != {'kind': 'directory'}}
    require(preparation.get('runtime') == context.native.RUNTIME
            and preparation.get('model') == context.native.MODEL
            and preparation.get('source_stage_files') == stage_files
            and preparation.get('runtime_derivation') == binding
            and result.get('runtime_derivation') == binding
            and preparation.get('model_card_sha256') == REVIEWED_MODEL_CARD['sha256']
            and preparation.get('preparer_sha256') == context.initial['product_files'][
                'carr-library/packaging/prepare_nemo_diarization.py']['sha256']
            and preparation.get('public_metadata_sha256') == context.initial['product_files'][
                'carr-library/scripts/qualification/res07/native_diarization_probe.py']['sha256']
            and manifest['files'][context.native.EXE] == actual_exe['sha256']
            and manifest['files'][context.preparer.UTF8_RECEIPT] == binding['sha256'],
            'The production manifest and original/derived asset provenance disagree.')
    for name, row in stage_before.items():
        if row != {'kind': 'directory'} and name != context.native.EXE:
            require(context.native._digest(pack / name) == row['sha256']
                    and (pack / name).stat().st_size == row['bytes'],
                    'Preparation changed an unrelated runtime, model or notice.')
    write_json(evidence / 'production-prepare-result.json', result)
    write_raw(evidence / 'production-runtime-manifest.json', manifest_bytes)
    write_raw(evidence / 'production-derivation.json', receipt_bytes)
    write_raw(evidence / 'production-preparation.json', preparation_bytes)
    before = context.native.inventory(pack)
    write_json(evidence / 'production-pack-before.json', before)
    observation = dict(result=result, elapsed_seconds=elapsed,
        actual_api='packaging.prepare_nemo_diarization.prepare',
        preparer_source=context.initial['product_files'][
            'carr-library/packaging/prepare_nemo_diarization.py'],
        derivation=derivation, complete_manifest_sha256=manifest_sha,
        stage_unchanged=True, unchanged_non_executable_payloads=True,
        source_stage=str(stage), runtime=str(pack),
        native_execution_by_preparer='NOT_RUN')
    return reviewed, pack, stage, stage_before, before, observation


def worker(context, work, output, source_report):
    require(os.name == 'nt', 'Actual production preparation and native observation require Windows.')
    require(not Path(work).exists() and not Path(output).exists(), 'Require fresh work and evidence roots.')
    plain(Path(work).parent, directory=True)
    plain(Path(output).parent, directory=True)
    require(shutil.disk_usage(Path(work).parent).free >= 2 * 1024**3,
            'Keep at least2GiB available before public preparation.')
    Path(work).mkdir()
    Path(output).mkdir()
    report = dict(schema=1, kind='nemo-production-pack-native-qualification', status='FAIL',
        source_before=context.initial, source_gate=admit_source_report(source_report, context),
        prior_public_observation=PRIOR_PUBLIC_OBSERVATION,
        application_build_install='NOT_RUN', private_recording_input=False,
        production_runtime_admission='NOT_GRANTED', native_inference='NOT_RUN',
        synthetic_timed_text=True, general_quality='NOT_CERTIFIED', listening='NOT_RUN')
    original_work, original_meta, original_sha = Path(work) / 'public-original', None, None
    executable, rule = None, 'RES07-Native-Pack-' + uuid4().hex
    firewall_state = dict(cleanup_required=False)
    primary = None
    try:
        report['phase'] = 'public_preparation'
        prepared = context.native.prepare(original_work, Path(output) / 'public-preparation', PRODUCT_COMMIT)
        original_sha = prepared['manifest_sha256']
        original_meta = context.native.review_pack(original_work, original_sha, PRODUCT_COMMIT)
        write_json(Path(output) / 'original-pack-manifest.json', original_meta)
        original_pack = original_work / 'pack'
        report['cpu_preflight'] = context.native.cpu_preflight()
        candidate = Path(work) / UNICODE_COMPONENT
        candidate.mkdir()
        report['phase'] = 'actual_production_pack_preparation'
        reviewed, pack, stage, stage_before, before, report['production_preparation'] = (
            prepare_product_pack(context, original_pack, original_meta, candidate, Path(output)))
        executable = reviewed.executable
        # Keep public media/reference separate from the published product pack.
        media_pack = candidate / 'Публічний-запис-😀'
        media_pack.mkdir()
        for name in (context.native.PCM_FILE, context.native.REFERENCE_FILE):
            copy_public_file(context, original_pack / name, media_pack / name,
                             original_meta['files'][name])
        media_before = context.native.inventory(media_pack)
        write_json(Path(output) / 'public-media-before.json', media_before)
        report['paths'] = dict(pack=str(pack), model=str(reviewed.model),
            media=str(media_pack / context.native.PCM_FILE),
            library=str(candidate / 'Бібліотека-😀'))
        require(all(UNICODE_COMPONENT in value for value in report['paths'].values()),
                'Every actual selected path must include the fixed Unicode and emoji component.')
        report['firewall_create'] = firewall_create(context, rule, executable, output, firewall_state)
        report['firewall_before'] = context.native.observe_firewall(rule, executable)
        report['phase'] = 'actual_prepared_native_observation'
        report['native_inference'] = 'ATTEMPTED'
        report['diagnostic'] = diagnostic_native(context, reviewed, media_pack, candidate,
                                                Path(output) / 'diagnostic-native')
        report['phase'] = 'actual_product_observation'
        report['product_source'] = context.service.source_identity(PRODUCT_COMMIT)
        report['cases'] = context.service.observe_cases(reviewed, media_pack / context.native.PCM_FILE,
            candidate / 'Бібліотека-😀', Path(output) / 'product')
        require([r.get('name') for r in report['cases']] == ['ami-public', 'silence-control']
                and all(r.get('status') == 'PASS' for r in report['cases']),
                'Both unchanged actual product observations are required.')
        reviewed.manifest.verify(require_complete=True, require_unlinked=True)
        require(context.native.inventory(pack) == before, 'The prepared runtime changed during inference.')
        require(context.native.inventory(stage) == stage_before, 'The independent input stage changed.')
        require(context.native.inventory(media_pack) == media_before, 'The fixed copied public media changed.')
        report['firewall_after'] = context.native.observe_firewall(rule, executable)
        report['os_network_isolation'] = bool(report['firewall_before'].get('enforced')
                                               and report['firewall_after'].get('enforced'))
        report['os_network_isolation_scope'] = 'EXACT_PRIMARY_PREPARED_EXECUTABLE_ONLY'
        report.update(status='PASS', phase='complete', native_inference='ACTUAL_PRODUCTION_PACK_MODEL',
                      unicode_model_media_library_paths='OBSERVED',
                      original_public_pack_unchanged=True, production_pack_unchanged=True,
                      source_stage_unchanged=True, public_media_unchanged=True)
    except BaseException as error:
        primary = error
    if firewall_state['cleanup_required']:
        try:
            report['firewall_cleanup'] = firewall_remove(context, rule, executable, output)
        except BaseException as error:
            primary = retain(primary, error, 'Exact firewall cleanup also failed')
    if original_meta is not None:
        try:
            require(context.native.review_pack(original_work, original_sha, PRODUCT_COMMIT) == original_meta,
                    'The original public pack changed.')
            report['original_public_pack_unchanged'] = True
        except BaseException as error:
            primary = retain(primary, error, 'Original public-pack revalidation also failed')
    try:
        report['source_after'] = recheck(context)
    except BaseException as error:
        primary = retain(primary, error, 'Source revalidation also failed')
    if primary is not None:
        report.update(status='FAIL', error=error_record(primary))
    try:
        write_json(Path(output) / 'worker-report.json', report)
    except BaseException as error:
        primary = retain(primary, error, 'Native worker report also failed')
    print('NEMO_NATIVE_REPORT ' + json.dumps(report, ensure_ascii=True), flush=True)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return report


def evidence_inventory(root):
    result, total = {}, 0
    for path in sorted(Path(root).rglob('*')):
        if path.is_dir():
            plain(path, directory=True)
            continue
        require(path.suffix.lower() in ALLOW_EVIDENCE, 'Only bounded diagnostic evidence may be retained.')
        row = file_row(path, MAX_LOG)
        total += row['bytes']
        require(total <= MAX_EVIDENCE and len(result) < MAX_EVIDENCE_FILES,
                'Diagnostic evidence exceeds its total allowance.')
        result[path.relative_to(root).as_posix()] = row
    return result


def qualify(context, work, output, source_report):
    output = Path(output).absolute()
    plain(output.parent, directory=True)
    output.mkdir()
    report = dict(schema=1, kind='nemo-production-pack-owned-qualification', status='FAIL',
        source_before=context.initial, source_gate=admit_source_report(source_report, context),
        application_build_install='NOT_RUN', production_runtime_admission='NOT_GRANTED')
    primary = None
    try:
        command = [sys.executable, '-I', '-B', '-X', 'utf8', Path(__file__).resolve(), '_worker',
            '--product', context.product, '--control-commit', context.control_commit,
            '--work', Path(work).absolute(), '--evidence', output / 'observations',
            '--source-report', Path(source_report).absolute()]
        result, process = run_record(context, command, output, 'owned-worker', timeout=2300)
        report['process'] = process
        report['worker'] = json_read(output / 'observations/worker-report.json')
        require(result.returncode == 0 and report['worker'].get('status') == 'PASS',
                'The exact owned native worker did not complete successfully.')
        require(report['worker'].get('source_before') == context.initial
                and report['worker'].get('source_after', {}).get('identity') == context.initial,
                'The native worker used different source bytes.')
        report['status'] = 'PASS'
    except BaseException as error:
        primary = error
    try:
        report['source_after'] = recheck(context)
        report['files'] = evidence_inventory(output)
    except BaseException as error:
        primary = retain(primary, error, 'Final source/evidence review also failed')
    if primary is not None:
        report.update(status='FAIL', error=error_record(primary))
    try:
        write_json(output / 'qualification.json', report)
    except BaseException as error:
        primary = retain(primary, error, 'Final qualification record also failed')
    print('NEMO_QUALIFICATION ' + json.dumps(report, ensure_ascii=True), flush=True)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', choices=('contracts', 'qualify', '_worker'))
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--source-report', type=Path)
    args = parser.parse_args(argv)
    if args.action != 'contracts' and (args.work is None or args.source_report is None):
        parser.error('The native diagnostic requires fresh work and the exact preceding source report.')
    context = bind(args.product, args.control_commit)
    if args.action == 'contracts':
        source_contracts(context, args.evidence)
    elif args.action == 'qualify':
        qualify(context, args.work, args.evidence, args.source_report)
    else:
        worker(context, args.work, args.evidence, args.source_report)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
