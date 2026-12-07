"""Prepare pinned portable NVDA without starting the screen reader or launcher.

This is preparation tooling, not an installed application dependency. The
private process-owner import leaves source/installed product origins intact.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
from time import monotonic


CHECKOUT = Path(__file__).resolve().parents[1]
VERSION = '2026.3.2'
ASSET_URL = ('https://github.com/nvaccess/nvda/releases/download/'
             'release-2026.3.2/nvda_2026.3.2.exe')
ASSET_BYTES = 70215952
ASSET_SHA256 = 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e'
EXTRACTION_SECONDS = 120
UPSTREAM_COMMIT = '4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42'
PORTABLE_PIN = dict(files=1878, total_bytes=341143584,
    manifest_sha256='036a3e4ad11513ee64f347d4d3e4bcd8f21ef7783838f4bec0dfd5130eb9130f',
    executable_sha256='23cadc236ad260d237c3ae3e6f2f3a58fc669f8bde6d9529a680a5a921037871',
    alias_source='nvda_noUIAccess.exe', upstream_commit=UPSTREAM_COMMIT)
MAX_ENTRIES = 10000
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024
MAX_LOG_BYTES = 4 * 1024 * 1024
ARCHIVE_PREFIX = '$PLUGINSDIR/app/'
ARCHIVE_PLUGINS = frozenset(('$PLUGINSDIR/System.dll', '$PLUGINSDIR/Banner.dll'))
UNKNOWN_NSIS_SIZE = ARCHIVE_PREFIX + 'winrt/windows/storage/streams/_table.pywinrt'
SOURCE_INPUTS = (
    'scripts/prepare_nvda_portable.py', 'scripts/nvda-runtime.json', 'scripts/ci_check.py',
    'src/carr_library/audio/capture_process.py', 'src/carr_library/audio/capture_types.py',
    'src/carr_library/audio/cleanup.py', 'src/carr_library/audio/windows_job.py',
    'src/carr_library/file_publication.py',
)
PROFILE = '''[general]
language = en
showWelcomeDialogAtStartup = False
saveConfigurationOnExit = False
askToExit = False
[update]
askedAllowUsageStats = True
autoCheck = False
startupNotification = False
allowUsageStats = False
'''


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def admit_source(commit):
    require(re.fullmatch(r'[0-9a-f]{40}', commit) is not None, 'Use an exact source commit.')
    actual = subprocess.check_output(
        ['git', '--no-replace-objects', 'rev-parse', 'HEAD'], cwd=CHECKOUT,
        text=True, timeout=10).strip()
    require(actual == commit, 'NVDA preparation checkout differs from the selected source.')
    for arguments in (
        ['ls-files', '--error-unmatch', '--', *SOURCE_INPUTS],
        ['diff', '--no-ext-diff', '--exit-code', 'HEAD', '--', *SOURCE_INPUTS],
    ):
        result = subprocess.run(['git', '--no-replace-objects', *arguments], cwd=CHECKOUT,
                                capture_output=True, timeout=10, check=False)
        require(result.returncode == 0, 'NVDA preparation inputs differ from the selected source.')


def admit_runner(commit):
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
            and os.environ.get('RUNNER_OS') == 'Windows',
            'Portable NVDA preparation requires a disposable GitHub-hosted Windows runner.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Run preparation with Python -I -B.')
    admit_source(commit)
    root = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    require(root.is_dir(), 'RUNNER_TEMP must be an existing directory.')
    return root


def _regular_file(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not
            getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            'NVDA preparation requires ordinary files without links or reparse points.')
    return info


def _absent(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise RuntimeError('NVDA preparation output must be new and absent: ' + path.name)


def admit_paths(installer, portable, log, runner_temp):
    installer = installer.absolute()
    _regular_file(installer)
    installer = installer.resolve(strict=True)
    portable = portable.parent.resolve(strict=True) / portable.name
    log = log.parent.resolve(strict=True) / log.name
    require(installer.is_relative_to(runner_temp) and portable.is_relative_to(runner_temp),
            'Installer and portable NVDA must stay inside RUNNER_TEMP.')
    _absent(portable)
    _absent(log)
    require(not log.is_relative_to(portable), 'Keep the setup log outside the portable output.')
    return installer, portable, log


def verify_asset(installer, pin):
    before = _regular_file(installer)
    require(before.st_size == pin['bytes'], 'Official pinned NVDA asset size mismatch.')
    digest = hashlib.sha256()
    with installer.open('rb') as stream:
        remaining = pin['bytes']
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            require(bool(block), 'Official pinned NVDA asset was truncated during validation.')
            digest.update(block)
            remaining -= len(block)
        require(not stream.read(1), 'Official pinned NVDA asset grew during validation.')
    after = _regular_file(installer)
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            'Official pinned NVDA asset changed during validation.')
    require(digest.hexdigest() == pin['sha256'], 'Official pinned NVDA asset SHA256 mismatch.')


def release_pin():
    pin = json.loads((CHECKOUT / 'scripts/nvda-runtime.json').read_text(encoding='utf-8'))
    require(pin.get('schema') == 1 and pin.get('version') == VERSION
            and pin.get('url') == ASSET_URL and pin.get('bytes') == ASSET_BYTES
            and pin.get('sha256') == ASSET_SHA256,
            'Portable preparation requires the reviewed official NVDA 2026.3.2 pin.')
    return pin


def process_owner():
    # The required-test runner already loads these stdlib-only helpers under a
    # private namespace, without importing/shadowing the installed product.
    runner = runpy.run_path(str(CHECKOUT / 'scripts/ci_check.py'))
    owner = runner['_process_owner']()
    require(Path(owner.__file__).resolve() == CHECKOUT / 'src/carr_library/audio/capture_process.py',
            'Unexpected preparation process-owner origin.')
    return owner


def require_no_nvda():
    command = ("@(Get-CimInstance Win32_Process -ErrorAction Stop -Filter \"Name = 'nvda.exe' OR "
               "Name = 'nvda_noUIAccess.exe' OR Name = 'nvda_slave.exe'\").Count")
    powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command', command],
                            capture_output=True, text=True, timeout=15, check=True)
    require(result.stdout.strip() == '0',
            'An NVDA process already exists. No instance or configuration will be replaced.')


def extract_portable(installer, portable, log, *, owner):
    """Historical launcher ownership contract; the CLI uses data-only copying.

    Kept for its original lifecycle regression cases. Launching even a silent
    portable creator initializes accessibility before copying the files, so it
    is not the current preparation route.
    """
    _absent(portable)
    _absent(log)
    private = Path(tempfile.mkdtemp(prefix='nvda-bootstrap-', dir=portable.parent))
    process = None
    primary = None
    settled = True
    try:
        profile = private / 'profile'
        profile.mkdir()
        (profile / 'nvda.ini').write_text(PROFILE, encoding='utf-8')
        environment = dict(os.environ)
        for name in ('APPDATA', 'LOCALAPPDATA', 'TEMP'):
            directory = private / name.lower()
            directory.mkdir()
            environment[name] = str(directory)
        environment['TMP'] = environment['TEMP']
        process = owner.start_owned_process([
            str(installer), '--create-portable-silent', '--minimal', '--ease-of-access', '--no-sr-flag',
            '--portable-path=' + str(portable), '--config-path=' + str(profile), '--log-file=' + str(log),
        ], cwd=str(private), env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        settled = False
        code = process.wait(timeout=EXTRACTION_SECONDS)
        require(type(code) is int and code == 0, 'Portable NVDA extraction failed: ' + str(code))
    except BaseException as exc:
        primary = exc
        raise
    finally:
        if process is not None:
            try:
                require(owner.stop_owned_process(process) is True,
                        'The owned NVDA extraction family has not confirmed shutdown.')
                settled = True
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note('NVDA extraction family cleanup also failed: ' + str(cleanup))
        if settled:
            try:
                shutil.rmtree(private)
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note('NVDA bootstrap profile cleanup also failed: ' + str(cleanup))
    info = portable.lstat()
    require(stat.S_ISDIR(info.st_mode) and not
            getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            'Portable NVDA output must be an ordinary owned directory.')
    executable = portable / 'nvda.exe'
    require(_regular_file(executable).st_size > 0,
            'The official installer did not create a nonempty portable nvda.exe.')
    return executable


def _directory(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and not
            getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            'Portable preparation requires ordinary directories without reparse points.')
    return info


def _identity(info):
    return info.st_dev, info.st_ino, info.st_mode


def _check_deadline(deadline):
    require(monotonic() < deadline, 'Portable NVDA data extraction exceeded its deadline.')


def _file_record(path, *, deadline):
    _check_deadline(deadline)
    before = _regular_file(path)
    require(before.st_nlink == 1 and before.st_size <= MAX_FILE_BYTES,
            'Portable payload contains a hard link or oversized file.')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        require(stat.S_ISREG(opened.st_mode)
                and (opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino),
                'Portable payload changed while opening a file.')
        remaining = before.st_size
        while remaining:
            _check_deadline(deadline)
            block = stream.read(min(1024 * 1024, remaining))
            require(bool(block), 'Portable payload was truncated during verification.')
            digest.update(block)
            remaining -= len(block)
        require(not stream.read(1), 'Portable payload grew during verification.')
    after = _regular_file(path)
    require((_identity(before), before.st_size, before.st_mtime_ns, before.st_ctime_ns)
            == (_identity(after), after.st_size, after.st_mtime_ns, after.st_ctime_ns),
            'Portable payload changed during verification.')
    return dict(bytes=before.st_size, sha256=digest.hexdigest())


def _copy_regular(source_path, target_path, expected, *, deadline):
    before = _regular_file(source_path)
    require(before.st_nlink == 1 and before.st_size == expected['bytes'],
            'Original distribution file changed before copying.')
    _directory(target_path.parent)
    digest, remaining = hashlib.sha256(), expected['bytes']
    with source_path.open('rb') as source, target_path.open('xb') as target:
        opened = os.fstat(source.fileno())
        require(stat.S_ISREG(opened.st_mode)
                and (opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino),
                'Original distribution file changed while opening.')
        while remaining:
            _check_deadline(deadline)
            block = source.read(min(1024 * 1024, remaining))
            require(bool(block), 'Original distribution file was truncated during copy.')
            digest.update(block)
            target.write(block)
            remaining -= len(block)
        require(not source.read(1) and digest.hexdigest() == expected['sha256'],
                'Original distribution bytes changed during copy.')
    require(_file_record(source_path, deadline=deadline) == expected,
            'Original distribution file changed after copying.')


def _member_path(value):
    require(type(value) is str and 0 < len(value) <= 1024,
            'Invalid archive member path.')
    value = value.replace('\\', '/')
    parts = value.split('/')
    require(all(part not in ('', '.', '..') and not part.endswith((' ', '.'))
                and not any(ord(char) < 32 or char in ':<>"|?*' for char in part)
                and re.fullmatch(r'(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])', part.split('.')[0]) is None
                for part in parts), 'Unsafe archive member path.')
    return value


def parse_archive_listing(raw):
    require(len(raw) <= MAX_LOG_BYTES, 'Archive listing exceeded its byte bound.')
    value = raw.decode('utf-8-sig', errors='strict').replace('\r\n', '\n').strip('\n')
    records, folded, total = {}, set(), 0
    for block in value.split('\n\n'):
        fields = {}
        for line in block.splitlines():
            require(' = ' in line, 'Unexpected archive listing format.')
            key, field = line.split(' = ', 1)
            require(key not in fields, 'Repeated archive listing field.')
            fields[key] = field
        path = _member_path(fields.get('Path'))
        require(path in ARCHIVE_PLUGINS or path.startswith(ARCHIVE_PREFIX),
                'The pinned archive contains an unexpected payload root.')
        require(path.casefold() not in folded, 'Archive member case collision or duplicate.')
        folded.add(path.casefold())
        require(fields.get('Folder', '-') == '-' and not fields.get('Symbolic Link')
                and not fields.get('Hard Link') and fields.get('Encrypted', '-') == '-'
                and not fields.get('Attributes', '').startswith('D'),
                'Archive entries must be ordinary unencrypted files.')
        size = fields.get('Size')
        if size == '' and path == UNKNOWN_NSIS_SIZE:
            # The pinned solid NSIS listing omits only its final member's size.
            # Actual size and every final byte are checked against PORTABLE_PIN.
            size = None
        else:
            require(type(size) is str and re.fullmatch(r'[0-9]{1,10}', size) is not None,
                    'Archive member has an invalid or unknown size.')
            size = int(size)
            require(size <= MAX_FILE_BYTES, 'Archive member exceeds its file allowance.')
            total += size
        records[path] = size
        require(len(records) <= MAX_ENTRIES and total <= MAX_TOTAL_BYTES,
                'Archive inventory exceeds its finite allowance.')
    require(ARCHIVE_PLUGINS <= records.keys() and ARCHIVE_PREFIX + 'nvda_noUIAccess.exe' in records,
            'The complete pinned distribution payload is missing.')
    paths = set(records)
    require(not any('/'.join(path.split('/')[:index]) in paths
                    for path in paths for index in range(1, len(path.split('/')))),
            'Archive contains a file/directory prefix collision.')
    return records


def _tree_manifest(root, *, deadline):
    root_identity = _identity(_directory(root))
    pending, files, directories, folded, total, entries = [root], [], set(), set(), 0, 0
    while pending:
        _check_deadline(deadline)
        directory = pending.pop()
        before = _identity(_directory(directory))
        with os.scandir(directory) as children:
            for entry in children:
                entries += 1
                require(entries <= MAX_ENTRIES, 'Extracted tree exceeds its entry allowance.')
                path = Path(entry.path)
                relative = _member_path(path.relative_to(root).as_posix())
                require(relative.casefold() not in folded, 'Extracted path has a case collision.')
                folded.add(relative.casefold())
                info = path.lstat()
                if stat.S_ISDIR(info.st_mode):
                    _directory(path)
                    directories.add(relative)
                    pending.append(path)
                else:
                    row = _file_record(path, deadline=deadline)
                    total += row['bytes']
                    require(total <= MAX_TOTAL_BYTES, 'Extracted tree exceeds its byte allowance.')
                    files.append(dict(path=relative, **row))
        require(_identity(_directory(directory)) == before, 'Extracted directory changed during validation.')
    require(_identity(_directory(root)) == root_identity, 'Extracted root changed during validation.')
    return sorted(files, key=lambda row: row['path']), directories


def admit_extractor(selected=None):
    expected = Path(os.environ['ProgramFiles']) / '7-Zip' / '7z.exe'
    path = expected if selected is None else selected.absolute()
    require(path == expected, 'Use only the known host ProgramFiles 7-Zip executable.')
    for directory in (path.parent, path.parent.parent):
        _directory(directory)
    _regular_file(path)
    _regular_file(path.with_name('7z.dll'))
    return path


def _archive_command(arguments, *, private, owner, state, deadline, label):
    output = (private / (label + '.stdout')).open('xb+')
    errors = None
    process, primary, operation_error = None, None, None
    try:
        errors = (private / (label + '.stderr')).open('xb+')
        environment = dict(os.environ)
        environment['TEMP'] = environment['TMP'] = str(private)
        process = owner.start_owned_process(arguments, cwd=str(private), env=environment,
                                            stdout=output, stderr=errors)
        state['settled'] = False
        while True:
            _check_deadline(deadline)
            require(all(os.fstat(stream.fileno()).st_size <= MAX_LOG_BYTES for stream in (output, errors)),
                    'Archive process output exceeded its byte bound.')
            try:
                code = process.wait(timeout=min(.05, deadline - monotonic()))
            except subprocess.TimeoutExpired:
                continue
            require(type(code) is int and code == 0, 'Data-only archive extraction failed: ' + str(code))
            break
    except BaseException as exc:
        primary = operation_error = exc
        raise
    finally:
        if process is not None:
            try:
                require(owner.stop_owned_process(process) is True,
                        'The owned archive family has not confirmed shutdown.')
                state['settled'] = True
            except BaseException as cleanup:
                if primary is None:
                    primary = cleanup
                else:
                    primary.add_note('Archive family cleanup also failed: ' + str(cleanup))
        for stream in (errors, output):
            if stream is not None:
                try:
                    stream.close()
                except BaseException as cleanup:
                    if primary is None:
                        primary = cleanup
                    else:
                        primary.add_note('Archive log close also failed: ' + str(cleanup))
        # A handled exception in the caller is unrelated to this operation.
        # Only our own operation error is already propagating through finally.
        if primary is not None and operation_error is None:
            raise primary
    require((private / (label + '.stdout')).stat().st_size <= MAX_LOG_BYTES
            and (private / (label + '.stderr')).stat().st_size <= MAX_LOG_BYTES,
            'Archive process output exceeded its byte bound.')
    return (private / (label + '.stdout')).read_bytes()


def _manifest_identity(manifest):
    raw = json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode('ascii')
    return dict(files=len(manifest), total_bytes=sum(row['bytes'] for row in manifest),
                manifest_sha256=hashlib.sha256(raw).hexdigest())


def _require_portable_manifest(manifest, reviewed):
    identity = _manifest_identity(manifest)
    by_name = {row['path']: row for row in manifest}
    require(all(identity[key] == reviewed[key] for key in identity)
            and by_name.get('nvda.exe', {}).get('sha256') == reviewed['executable_sha256']
            and by_name.get('nvda.exe', {}).get('sha256')
            == by_name.get(reviewed['alias_source'], {}).get('sha256'),
            'Portable bytes differ from the exact reviewed distribution manifest.')


def reviewed_tree_manifest(root):
    """Re-admit the entire fixed portable payload before real NVDA execution."""
    manifest, _ = _tree_manifest(Path(root), deadline=monotonic() + EXTRACTION_SECONDS)
    _require_portable_manifest(manifest, PORTABLE_PIN)
    return manifest


def prepare_from_distribution(installer, portable, log, *, owner, extractor, pin, source_commit):
    """Copy the pinned NSIS app tree; never execute NVDA during preparation.

    Source for the layout: nvaccess/nvda@4bdd1e4, source/installer.py,
    copyProgramFiles (203-221) and createPortableCopy (1037-1046): exclude top
    userConfig/systemConfig and nvda.exe, then copy nvda_noUIAccess.exe to
    nvda.exe. The launcher initializes global COM proxies before portable copy;
    see source/core.py (733, 905, 947-960) and upstream issues 20365 / 15884.
    """
    _absent(portable)
    _absent(log)
    parent_identity = _identity(_directory(portable.parent))
    deadline = monotonic() + EXTRACTION_SECONDS
    verify_asset(installer, pin)
    extractor_files = [extractor]
    if extractor.name.casefold() == '7z.exe':
        extractor_files.append(extractor.with_name('7z.dll'))
    extractor_identity = {str(path): _file_record(path, deadline=deadline) for path in extractor_files}
    private = Path(tempfile.mkdtemp(prefix='nvda-distribution-', dir=portable.parent))
    private_identity = _identity(_directory(private))
    state, primary, manifest = {'settled': True}, None, None
    try:
        listing = _archive_command([str(extractor), 'l', '-slt', '-ba', '-sccUTF-8', '--', str(installer)],
            private=private, owner=owner, state=state, deadline=deadline, label='listing')
        members = parse_archive_listing(listing)
        verify_asset(installer, pin)
        require({str(path): _file_record(path, deadline=deadline) for path in extractor_files}
                == extractor_identity, 'The host archive extractor changed before extraction.')
        extracted = private / 'extracted'
        extracted.mkdir()
        _archive_command([str(extractor), 'x', '-y', '-bd', '-bb0', '-sccUTF-8', '-o' + str(extracted),
                          '--', str(installer)], private=private, owner=owner, state=state,
                         deadline=deadline, label='extraction')
        archive_manifest, directories = _tree_manifest(extracted, deadline=deadline)
        actual = {row['path']: row for row in archive_manifest}
        expected_directories = {'/'.join(path.split('/')[:index])
                                for path in members for index in range(1, len(path.split('/')))}
        require(actual.keys() == members.keys() and directories == expected_directories
                and all(size is None or actual[path]['bytes'] == size for path, size in members.items()),
                'Extracted archive differs from its admitted member inventory.')
        stage = private / 'portable'
        stage.mkdir()
        app = extracted / '$PLUGINSDIR' / 'app'
        selected = [row for row in archive_manifest if row['path'].startswith(ARCHIVE_PREFIX)
                    and row['path'][len(ARCHIVE_PREFIX):].split('/')[0].casefold()
                    not in ('userconfig', 'systemconfig', 'nvda.exe')]
        for row in selected:
            _check_deadline(deadline)
            relative = row['path'][len(ARCHIVE_PREFIX):]
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            _copy_regular(app / relative, destination,
                          {key: row[key] for key in ('bytes', 'sha256')}, deadline=deadline)
        alias = actual[ARCHIVE_PREFIX + 'nvda_noUIAccess.exe']
        _copy_regular(stage / 'nvda_noUIAccess.exe', stage / 'nvda.exe',
                      {key: alias[key] for key in ('bytes', 'sha256')}, deadline=deadline)
        require(_tree_manifest(extracted, deadline=deadline) == (archive_manifest, directories),
                'Original distribution changed while preparing portable files.')
        manifest, _ = _tree_manifest(stage, deadline=deadline)
        _require_portable_manifest(manifest, pin['portable_copy'])
        verify_asset(installer, pin)
        require({str(path): _file_record(path, deadline=deadline) for path in extractor_files}
                == extractor_identity, 'The host archive extractor changed during preparation.')
        require(_identity(_directory(portable.parent)) == parent_identity
                and _identity(_directory(private)) == private_identity,
                'Portable staging parent changed before publication.')
        publisher = runpy.run_path(str(CHECKOUT / 'src/carr_library/file_publication.py'))
        publisher['publish_directory_no_replace'](stage, portable)
        require(_tree_manifest(portable, deadline=deadline)[0] == manifest,
                'Published portable bytes differ from the admitted stage.')
    except BaseException as exc:
        primary = exc
        raise
    finally:
        if state['settled']:
            try:
                require(_identity(_directory(private)) == private_identity,
                        'Private archive stage was replaced before cleanup.')
                shutil.rmtree(private)
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note('Private archive stage cleanup also failed: ' + str(cleanup))
    receipt = dict(schema=1, status='PREPARED', preparation='pinned_distribution_portable_copy',
        source_commit=source_commit, version=pin['version'], upstream_commit=UPSTREAM_COMMIT,
        installer_sha256=pin['sha256'], installer_bytes=pin['bytes'], extractor=extractor_identity,
        executable=str(portable / 'nvda.exe'), executable_sha256=pin['portable_copy']['executable_sha256'],
        alias_source=pin['portable_copy']['alias_source'], manifest=manifest, **_manifest_identity(manifest),
        owned_family='SETTLED', temporary_stage='REMOVED', nvda_started=False, runtime_acceptance='NOT_RUN')
    raw = (json.dumps(receipt, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode('ascii')
    require(len(raw) <= MAX_LOG_BYTES, 'Portable preparation receipt exceeded its byte bound.')
    with log.open('xb') as stream:
        stream.write(raw)
    return dict(status='PREPARED', preparation=receipt['preparation'], executable=receipt['executable'],
                receipt=str(log), receipt_sha256=hashlib.sha256(raw).hexdigest(), **_manifest_identity(manifest))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installer', type=Path, required=True)
    parser.add_argument('--portable', type=Path, required=True)
    parser.add_argument('--log', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--extractor', type=Path)
    args = parser.parse_args(argv)
    runner_temp = admit_runner(args.source_commit)
    installer, portable, log = admit_paths(args.installer, args.portable, args.log, runner_temp)
    pin = release_pin()
    require(pin.get('portable_copy') == PORTABLE_PIN,
            'Use the exact reviewed pinned-distribution portable-copy manifest.')
    verify_asset(installer, pin)
    owner = process_owner()
    require_no_nvda()
    extractor = admit_extractor(args.extractor)
    result = prepare_from_distribution(installer, portable, log, owner=owner,
        extractor=extractor, pin=pin, source_commit=args.source_commit)
    require_no_nvda()
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
