"""Extract the pinned NVDA in one disposable runner-owned process family.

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


CHECKOUT = Path(__file__).resolve().parents[1]
VERSION = '2026.3.2'
ASSET_URL = ('https://github.com/nvaccess/nvda/releases/download/'
             'release-2026.3.2/nvda_2026.3.2.exe')
ASSET_BYTES = 70215952
ASSET_SHA256 = 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e'
EXTRACTION_SECONDS = 120
SOURCE_INPUTS = (
    'scripts/prepare_nvda_portable.py', 'scripts/nvda-runtime.json', 'scripts/ci_check.py',
    'src/carr_library/audio/capture_process.py', 'src/carr_library/audio/capture_types.py',
    'src/carr_library/audio/cleanup.py', 'src/carr_library/audio/windows_job.py',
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
    """Retain the private profile until the exact extraction family is quiet."""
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installer', type=Path, required=True)
    parser.add_argument('--portable', type=Path, required=True)
    parser.add_argument('--log', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args(argv)
    runner_temp = admit_runner(args.source_commit)
    installer, portable, log = admit_paths(args.installer, args.portable, args.log, runner_temp)
    pin = release_pin()
    verify_asset(installer, pin)
    owner = process_owner()
    require_no_nvda()
    executable = extract_portable(installer, portable, log, owner=owner)
    require_no_nvda()
    print(json.dumps(dict(status='PASS', source_commit=args.source_commit, version=pin['version'],
                         installer_sha256=pin['sha256'], installer_bytes=pin['bytes'],
                         executable=str(executable), owned_family='SETTLED', private_profile='REMOVED'),
                     ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
