"""Native install/repair/uninstall acceptance for the exact compiled setup.

Execute only in an isolated Windows CI account. Actual compiled Inno and the
existing sealed offline runtime are required; no native operation is mocked.
The JSON result contains identity and outcomes, never a public binary upload.
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import time

from carr_library.audio.windows_job import JobProcess
from carr_library.audio.cleanup import pending_cleanup
from carr_library.audio.capture_types import AudioCleanupPending

REGISTRY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\{7421E0E1-9394-4A8D-8AF8-DAD3CF947D18}_is1'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def registry():
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
    except FileNotFoundError:
        return None
    # Missing values in an existing key are not an absent installation. Let
    # that error refuse this isolated acceptance before any program changes.
    with key:
        return {name: winreg.QueryValueEx(key, name)[0] for name in
                ('InstallLocation', 'UninstallString', 'ModifyPath', 'NoModify')}


def active_job_processes(child):
    """Use the exact shared owner's live handle, never PID enumeration."""
    if not getattr(child, '_job', None):
        raise RuntimeError('The native acceptance process has no live owned job.')
    return child._active_processes()


def wait_owned_tree(child, *, deadline):
    # Inno 6.7.4 asks its first-phase uninstaller to exit before the second
    # phase removes its executable. Retain our existing private Job until that
    # descendant finishes; closing it immediately would abort real cleanup.
    while active_job_processes(child):
        if time.monotonic() >= deadline:
            raise TimeoutError('The owned native installation tree did not finish.')
        time.sleep(0.05)


def wait_cleanup_owner(owner):
    """Retain stream and native ownership until a failed shutdown is confirmed."""
    try:
        print('Waiting for owned native acceptance processes to stop.', flush=True)
    except (OSError, UnicodeError):
        # A closed console must not release ownership of a live process tree.
        pass
    interrupted = None
    while not owner.quiescent_event.is_set():
        try:
            owner.close()
            owner.quiescent_event.wait(.25)
        except (KeyboardInterrupt, SystemExit) as error:
            if interrupted is None:
                interrupted = error
    if interrupted is not None:
        raise interrupted


def stop_owned_process(child):
    try:
        if child.close() is False:
            raise RuntimeError('Native process cleanup is not confirmed.')
    except (Exception, KeyboardInterrupt, SystemExit) as error:
        pending = pending_cleanup(child.close,
            message='Native installation acceptance cleanup is still pending.')
        wait_cleanup_owner(pending.cleanup_owner)
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise


def owned_process(command, *, cwd, log, timeout=1200, success=True):
    environment = {k: v for k, v in os.environ.items()
                   if not k.upper().startswith(('PYTHON', 'PIP_'))}
    environment.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                       PIP_NO_INDEX='1', DO_NOT_TRACK='1')
    with log.open('xb') as stream:
        try:
            child = JobProcess([str(item) for item in command], cwd=cwd,
                env=environment, stdin_pipe=False, stdout=stream, stderr=stream)
        except AudioCleanupPending as error:
            wait_cleanup_owner(error.cleanup_owner)
            raise
        try:
            deadline = time.monotonic() + timeout
            result = child.wait(timeout=timeout)
            wait_owned_tree(child, deadline=deadline)
        finally:
            stop_owned_process(child)
    if (result == 0) != success:
        raise RuntimeError(f'Native acceptance failed at {log.name}: exit {result}')
    return result


def wait_ready(path, child, seconds=30):
    deadline = time.monotonic() + seconds
    while not path.exists():
        if child.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError('The real installed application lease worker did not become ready.')
        time.sleep(0.05)


# WScript.Shell.TargetPath can lose characters outside the process ANSI code
# page. Use the explicitly Unicode Shell-link interface on the actual .lnk;
# never Resolve/Save it or accept the lossy path as an installation alias.
# https://learn.microsoft.com/windows/win32/api/shobjidl_core/nn-shobjidl_core-ishelllinkw
UNICODE_SHORTCUTS_SCRIPT = r'''param([string]$Folder,[string]$Output)
$ErrorActionPreference='Stop'
Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

[ComImport, Guid("00021401-0000-0000-C000-000000000046")]
class NativeShellLink {}

// GetPath is the first method after IUnknown in the IShellLinkW vtable.
// Only that read-only method is exposed; IPersistFile.Load is also read-only.
[ComImport, Guid("000214F9-0000-0000-C000-000000000046"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface UnicodeShellLink {
    [PreserveSig]
    int GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path,
                int characters, IntPtr findData, uint flags);
}

public static class ShortcutTarget {
    public static string Read(string filename) {
        object link = new NativeShellLink();
        try {
            ((IPersistFile)link).Load(filename, 0); // STGM_READ
            StringBuilder path = new StringBuilder(32768);
            int result = ((UnicodeShellLink)link).GetPath(path, path.Capacity,
                                                         IntPtr.Zero, 4); // SLGP_RAWPATH
            if (result != 0 || path.Length == 0 || path.Length >= path.Capacity - 1)
                throw new InvalidOperationException("A shortcut has no complete Unicode target.");
            return path.ToString();
        } finally {
            Marshal.FinalReleaseComObject(link);
        }
    }
}
'@
$values=@{}
foreach($name in @('Resonance','Repair Resonance','Uninstall Resonance')) {
    $values[$name]=[ShortcutTarget]::Read((Join-Path $Folder ($name+'.lnk')))
}
$values | ConvertTo-Json | Set-Content -Encoding utf8 $Output
'''


def validate_shortcut_targets(root, result):
    expected = {'Resonance': root / 'app/ResearchLibrary.exe',
                'Repair Resonance': root / 'maintenance/ResonanceSetup.exe',
                'Uninstall Resonance': root / 'unins000.exe'}
    if type(result) is not dict or set(result) != set(expected):
        raise RuntimeError('The native shortcut target inventory is incomplete.')
    for name, path in expected.items():
        value = result[name]
        if type(value) is not str or not value or '\x00' in value or len(value) > 32767:
            raise RuntimeError('A native shortcut has an invalid target.')
        actual = Path(value)
        try:
            matches = (actual.is_absolute() and actual.is_file() and path.is_file()
                       and actual.resolve(strict=True) == path.resolve(strict=True)
                       and actual.samefile(path))
        except (OSError, ValueError):
            matches = False
        if not matches:
            raise RuntimeError(f'The {name} Start-menu shortcut targets another installation.')


def inspect_shortcuts(root, report):
    folder = Path(os.environ['APPDATA']) / 'Microsoft/Windows/Start Menu/Programs/Resonance'
    names = ('Resonance', 'Repair Resonance', 'Uninstall Resonance')
    if not all((folder / (name + '.lnk')).is_file() for name in names):
        raise RuntimeError('The per-user Start-menu shortcuts were not installed.')
    powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    script = report / 'inspect-shortcuts.ps1'
    script.write_text(UNICODE_SHORTCUTS_SCRIPT, encoding='utf-8')
    output = report / 'shortcuts.json'
    owned_process([powershell, '-NoProfile', '-NonInteractive', '-Sta', '-File', script,
                   '-Folder', folder, '-Output', output], cwd=report,
                  log=report / 'shortcuts-process.log', timeout=30)
    result = json.loads(output.read_text(encoding='utf-8-sig'))
    validate_shortcut_targets(root, result)
    return folder


HOLD_APPLICATION = """
from pathlib import Path
import sys
import time
from carr_library.installation_lease import application_lease
ready, release = map(Path, sys.argv[1:])
with application_lease():
    ready.write_text('ready')
    while not release.exists():
        time.sleep(.05)
"""

CREATE_LIBRARY = """
from pathlib import Path
import sys
from carr_library.application import LibraryApp
app = LibraryApp(Path(sys.argv[1]))
workspace = app.create_workspace('Installer fixture')
result = app.add_text(workspace, 'Synthetic retained source',
                      'Original Unicode Ω Україна\\f[pause 2]')
assert result['state'] == 'complete'
"""



def local_native_result(log, *, expected_status):
    """Read one actual bounded bootstrap outcome from the original Inno log."""
    raw = Path(log).read_bytes()
    if len(raw) > 16 * 1024**2:
        raise RuntimeError('The native preparation log exceeds its evidence bound.')
    text = raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Repeated native preparation field.')
            result[key] = value
        return result
    found = []
    for line in text.splitlines():
        position = line.find('{')
        if position < 0:
            continue
        value = line[position:].strip()
        if len(value) > 65536:
            continue
        try:
            record = json.loads(value, object_pairs_hook=unique)
        except (ValueError, TypeError):
            continue
        if (isinstance(record, dict) and record.get('schema') == 1
                and record.get('status') in {'PREPARED_NOT_INSTALLED', 'FAIL', 'CANCELLED'}):
            found.append(record)
    if len(found) != 1 or found[0].get('status') != expected_status:
        raise RuntimeError('Require the single actual native preparation outcome: ' + expected_status)
    return found[0]


def require_local_native_result(result, build, *, reused):
    plan = build.get('local_native_preparation')
    if (not isinstance(plan, dict) or plan.get('schema') != 1
            or plan.get('embedded_native_binaries') is not False
            or plan.get('explicit_download_consent_required') is not True
            or plan.get('repair_reuses_exact_owned_runtime') is not True):
        raise RuntimeError('The compiled setup is not the reviewed local acquisition profile.')
    for actual, expected in (('core_manifest_sha256', 'core_manifest_sha256'),
                             ('bundle_manifest_sha256', 'target_manifest_sha256'),
                             ('native_manifest_sha256', 'native_manifest_sha256')):
        if result.get(actual) != plan.get(expected):
            raise RuntimeError('The actual preparation differs from its predetermined manifest: ' + actual)
    if (result.get('schema') != 1 or result.get('status') != 'PREPARED_NOT_INSTALLED'
            or result.get('reused_installed_runtime') is not reused
            or type(result.get('owned_pid')) is not int or result['owned_pid'] <= 0
            or result.get('owned_cleanup') != 'PASS'
            or result.get('original_core_unchanged') is not True
            or result.get('installed_application_modified') is not False):
        raise RuntimeError('Actual native acquisition/reuse or owned settlement was not proved.')
    return result



def require_fresh_refusal(root, build):
    """A declined first acquisition may leave only its exact original reservation."""
    if {path.name for path in root.iterdir()} != {'managed-install.ini', 'installation.lease'}:
        raise RuntimeError('Unapproved setup left an unrecognized application or staging entry.')
    raw = {}
    for name, bound in (('managed-install.ini', 8192), ('installation.lease', 0)):
        path = root / name
        before = path.lstat()
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                or getattr(before, 'st_file_attributes', 0) & 0x400 or before.st_size > bound):
            raise RuntimeError('An unapproved setup reservation is not an ordinary bounded file.')
        with path.open('rb') as stream:
            raw[name] = stream.read(bound + 1)
            held = os.fstat(stream.fileno())
        after = path.lstat()
        if (not os.path.samestat(before, held) or not os.path.samestat(held, after)
                or len(raw[name]) != before.st_size or after.st_mtime_ns != before.st_mtime_ns):
            raise RuntimeError('The owned reservation changed during refusal observation.')
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    parser.read_string(raw['managed-install.ini'].decode('utf-8'))
    expected = dict(schema='1', product='Resonance.StandardInstall.v1', state='preparing',
                    bundle_sha256=build['bundle_manifest_sha256'],
                    setup_sha256=build['setup_sha256'], owner_sha256='0' * 64)
    if parser.sections() != ['installation'] or parser.defaults() or dict(parser['installation']) != expected:
        raise RuntimeError('The declined setup did not preserve its exact owned preparing reservation.')
    return {name: hashlib.sha256(value).hexdigest() for name, value in raw.items()}



def snapshot_native_repair(root):
    """Read every current application/maintenance byte before a refusal."""
    result = {}
    for top in ('app', 'maintenance'):
        pending = [root / top]
        while pending:
            directory = pending.pop()
            info = directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise RuntimeError('The native repair fixture must remain an ordinary owned tree.')
            with os.scandir(directory) as entries:
                rows = list(entries)
            for entry in rows:
                path = directory / entry.name
                info = path.lstat()
                if getattr(info, 'st_file_attributes', 0) & 0x400 or stat.S_ISLNK(info.st_mode):
                    raise RuntimeError('Native repair observation must not follow redirected files.')
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    if len(result) >= 100000:
                        raise RuntimeError('The actual installed inventory exceeds its original file bound.')
                    result[path.relative_to(root).as_posix()] = sha(path)
                else:
                    raise RuntimeError('The actual installed inventory has an unexpected entry.')
    for name in ('managed-install.ini', 'owned-files.json'):
        path = root / name
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise RuntimeError('The actual managed installation authority is not ordinary.')
        result[name] = sha(path)
    return result


def damage_native_fixture(root, build):
    """Change one byte only in this exact disposable installed DLL."""
    manifest_raw = (root / 'app/bundle-manifest.json').read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != build['bundle_manifest_sha256']:
        raise RuntimeError('The disposable installed target differs before the damage fixture.')
    manifest = json.loads(manifest_raw)
    name = 'native-runtime/bin/msvcp140.dll'
    path = root / 'app' / name
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or getattr(before, 'st_file_attributes', 0) & 0x400
            or not 1 <= before.st_size <= 4 * 1024**2):
        raise RuntimeError('The disposable native DLL is not the bounded ordinary sealed file.')
    with path.open('r+b') as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise RuntimeError('The native fixture changed before its owned edit.')
        original = stream.read(4 * 1024**2 + 1)
        if len(original) != before.st_size or hashlib.sha256(original).hexdigest() != manifest['files'][name]:
            raise RuntimeError('Only the exact installed original DLL may be the damage fixture.')
        changed = bytes((original[0] ^ 1,)) + original[1:]
        stream.seek(0)
        stream.write(changed)
        stream.flush()
        os.fsync(stream.fileno())
    if path.read_bytes() != changed:
        raise RuntimeError('The actual one-byte native damage did not persist.')
    return name, original, changed


def qualify_damaged_native_repair(root, work, report, record, common, *, existing_recovery):
    name, original, changed = damage_native_fixture(root, record)
    before = snapshot_native_repair(root)
    registered = registry()
    preserved = {path.name: {p.relative_to(path).as_posix(): sha(p)
                            for p in path.rglob('*') if p.is_file()}
                 for path in existing_recovery}
    setup = root / 'maintenance/ResonanceSetup.exe'
    owned_process([setup, *common, '/LOG=' + str(report / 'damaged-unapproved.log')],
                  cwd=work, log=report / 'damaged-unapproved-process.log', success=False)
    refused = local_native_result(report / 'damaged-unapproved.log', expected_status='FAIL')
    if (refused.get('error') != 'ValueError: The installed native supplement changed; approve a fresh download of the original files.'
            or snapshot_native_repair(root) != before or registry() != registered
            or set(work.glob(root.name + '-recovery-*')) != set(existing_recovery)):
        raise RuntimeError('Unapproved damaged-native repair must refuse without changing installed bytes.')
    owned_process([setup, *common, '/CARRLOCALNATIVE=YES',
                   '/LOG=' + str(report / 'damaged-approved.log')],
                  cwd=work, log=report / 'damaged-approved-process.log')
    prepared = require_local_native_result(local_native_result(
        report / 'damaged-approved.log', expected_status='PREPARED_NOT_INSTALLED'), record, reused=False)
    new_recovery = set(work.glob(root.name + '-recovery-*')) - set(existing_recovery)
    if len(new_recovery) != 1 or (root / 'app' / name).read_bytes() != original:
        raise RuntimeError('Approved repair did not restore the original native bytes and retain one previous tree.')
    retained = next(iter(new_recovery))
    if (retained / 'app' / name).read_bytes() != changed:
        raise RuntimeError('Approved repair did not retain the actual damaged DLL in recovery.')
    for path in existing_recovery:
        actual = {p.relative_to(path).as_posix(): sha(p) for p in path.rglob('*') if p.is_file()}
        if actual != preserved[path.name]:
            raise RuntimeError('A later repair changed earlier retained recovery data.')
    return dict(unapproved=refused, approved=prepared, damaged_path=name,
        original_sha256=hashlib.sha256(original).hexdigest(),
        damaged_sha256=hashlib.sha256(changed).hexdigest(),
        original_bytes_restored=True, damaged_bytes_retained=True, previous_recovery_unchanged=True)

def probe(setup, build_evidence, work, report, *, approve_local_native_download=False):
    if os.name != 'nt':
        raise RuntimeError('This gate requires native Windows; no skip substitutes for execution.')
    from carr_library.installation_lease import installation_lease
    record = json.loads(build_evidence.read_text(encoding='utf-8'))
    if (record.get('status') != 'BUILT_NOT_INSTALLED'
            or record.get('setup_sha256') != sha(setup)
            or record.get('release_status') != 'unsigned-private-candidate'):
        raise RuntimeError('Setup does not match its exact build evidence.')
    local_plan = record.get('local_native_preparation')
    if bool(local_plan) != bool(approve_local_native_download):
        raise RuntimeError('Use explicit local-native qualification only for its exact compiled profile.')
    preparation = {}
    if registry() is not None:
        raise RuntimeError('This account already has a Resonance installation; it will not be modified.')
    shortcuts = Path(os.environ['APPDATA']) / 'Microsoft/Windows/Start Menu/Programs/Resonance'
    if os.path.lexists(shortcuts):
        raise RuntimeError('This account has unowned Resonance shortcuts; they will not be modified.')
    work.mkdir(parents=False, exist_ok=False)
    report.mkdir(parents=False, exist_ok=False)
    root = work / 'Resonance installed Ω'
    common = ['/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-']
    # An actual fresh setup must not overwrite another program's same-name
    # Start-menu folder. This is our own isolated CI sentinel, not user data.
    shortcuts.mkdir(parents=True, exist_ok=False)
    sentinel = shortcuts / 'foreign-shortcut-sentinel.txt'
    sentinel.write_bytes(b'original synthetic Start-menu content')
    owned_process([setup, *common, '/DIR=' + str(root), '/LOG=' + str(report / 'foreign-shortcut.log')],
                  cwd=work, log=report / 'foreign-shortcut-process.log', timeout=90, success=False)
    if (sentinel.read_bytes() != b'original synthetic Start-menu content'
            or set(shortcuts.iterdir()) != {sentinel}
            or (root / 'app').exists() or (root / 'managed-install.ini').exists()):
        raise RuntimeError('Refused installation changed preexisting shortcut data or started bootstrap.')
    sentinel.unlink()
    shortcuts.rmdir()
    fresh_arguments = []
    if approve_local_native_download:
        owned_process([setup, *common, '/DIR=' + str(root),
                       '/LOG=' + str(report / 'unapproved-install.log')], cwd=work,
                      log=report / 'unapproved-install-process.log', timeout=120, success=False)
        refused = local_native_result(report / 'unapproved-install.log', expected_status='FAIL')
        if (refused.get('error') != 'ValueError: Explicit approval is required for the two original local setup downloads.'
                or registry() is not None or shortcuts.exists()
                or (root / 'app').exists() or (root / 'maintenance').exists()):
            raise RuntimeError('Unapproved fresh setup changed an installation or failed for another reason.')
        preparation['unapproved_fresh_install'] = refused
        preparation['unapproved_reservation'] = require_fresh_refusal(root, record)
        fresh_arguments = ['/CARRLOCALNATIVE=YES']
    owned_process([setup, *common, *fresh_arguments, '/DIR=' + str(root), '/LOG=' + str(report / 'install.log')],
                  cwd=work, log=report / 'install-process.log')
    if approve_local_native_download:
        preparation['fresh_install'] = require_local_native_result(
            local_native_result(report / 'install.log', expected_status='PREPARED_NOT_INSTALLED'),
            record, reused=False)
    python = root / 'app/.venv/Scripts/python.exe'
    if not python.is_file() or not (root / 'app/.venv/.installation-complete').is_file():
        raise RuntimeError('The actual offline installation did not complete.')
    registered = registry()
    if (not registered or Path(registered['InstallLocation']).resolve() != root.resolve()
            or registered['NoModify'] != 0
            or str(root / 'maintenance/ResonanceSetup.exe') not in registered['ModifyPath']):
        raise RuntimeError('Per-user uninstall/repair registration is incomplete.')
    shortcuts = inspect_shortcuts(root, report)
    launcher = root / 'app/ResearchLibrary.exe'
    owned_process([launcher, '--self-test'], cwd=work,
                  log=report / 'installed-native-self-test.log', timeout=300)
    owned_process([launcher, '--check-installation'], cwd=work,
                  log=report / 'installed-native-check.log', timeout=300)

    # Populate an actual SQLite library through the installed wheel, outside all
    # program files. This fixture contains only original synthetic text.
    library = work / 'external synthetic user library'
    owned_process([python, '-I', '-B', '-X', 'utf8', '-c', CREATE_LIBRARY, library], cwd=work,
                  log=report / 'create-library.log', timeout=60)
    before = {p.relative_to(library).as_posix(): sha(p)
              for p in library.rglob('*') if p.is_file()}
    if not before:
        raise RuntimeError('The installed application did not populate its synthetic library.')

    # The actual native launcher must reject maintenance before starting Python.
    with installation_lease(root, exclusive=True):
        owned_process([launcher, '--self-test'], cwd=work,
                      log=report / 'native-prelaunch-refused.log', timeout=15, success=False)
    ready, release = work / 'app-ready', work / 'app-release'
    try:
        child = JobProcess([str(python).upper(), '-I', '-B', '-X', 'utf8', '-c', HOLD_APPLICATION,
                           str(ready), str(release)], cwd=work,
                          stdin_pipe=False, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
    except AudioCleanupPending as error:
        wait_cleanup_owner(error.cleanup_owner)
        raise
    try:
        wait_ready(ready, child)
        owned_process([root / 'maintenance/ResonanceSetup.exe', *common,
                       '/LOG=' + str(report / 'busy-repair.log')], cwd=work,
                      log=report / 'busy-repair-process.log', timeout=90, success=False)
        owned_process([root / 'unins000.exe', *common,
                       '/LOG=' + str(report / 'busy-uninstall.log')], cwd=work,
                      log=report / 'busy-uninstall-process.log', timeout=30, success=False)
        if child.poll() is not None:
            raise RuntimeError('Maintenance stopped the running application.')
    finally:
        release.write_text('release')
        try:
            child.wait(timeout=10)
        finally:
            stop_owned_process(child)

    original_readme = (root / 'app/README.txt').read_bytes()
    changed = b'original user-modified recovery fixture\r\n'
    (root / 'app/README.txt').write_bytes(changed)
    (root / 'app/foreign-note.txt').write_bytes(b'user note must survive repair')
    owned_process([root / 'unins000.exe', *common,
                   '/LOG=' + str(report / 'modified-uninstall.log')], cwd=work,
                  log=report / 'modified-uninstall-process.log', timeout=180, success=False)
    if (root / 'app/README.txt').read_bytes() != changed:
        raise RuntimeError('Refused uninstall changed a modified file.')
    owned_process([root / 'maintenance/ResonanceSetup.exe', *common,
                   '/LOG=' + str(report / 'repair.log')], cwd=work,
                  log=report / 'repair-process.log')
    if approve_local_native_download:
        preparation['repair'] = require_local_native_result(
            local_native_result(report / 'repair.log', expected_status='PREPARED_NOT_INSTALLED'),
            record, reused=True)
    recovery = list(work.glob(root.name + '-recovery-*'))
    if (len(recovery) != 1 or (recovery[0] / 'app/README.txt').read_bytes() != changed
            or (recovery[0] / 'app/foreign-note.txt').read_bytes() != b'user note must survive repair'
            or (root / 'app/README.txt').read_bytes() != original_readme):
        raise RuntimeError('Repair did not retain changed/foreign files and rebuild the exact bundle.')
    owned_process([launcher, '--check-installation'], cwd=work,
                  log=report / 'repaired-native-check.log', timeout=300)
    if approve_local_native_download:
        preparation['damaged_native_repair'] = qualify_damaged_native_repair(
            root, work, report, record, common, existing_recovery=recovery)
        owned_process([launcher, '--check-installation'], cwd=work,
                      log=report / 'native-repaired-after-damage.log', timeout=300)
    owned_process([root / 'unins000.exe', *common,
                   '/LOG=' + str(report / 'uninstall.log')], cwd=work,
                  log=report / 'uninstall-process.log', timeout=300)
    if registry() is not None or (root / 'app').exists() or (root / 'maintenance').exists():
        try:
            uninstall_residual_diagnostics(root, report)
        except Exception:
            pass  # Diagnostics cannot replace this original acceptance failure.
        raise RuntimeError('Normal uninstall left program files or registration.')
    if set(path.name for path in root.iterdir()) != {'managed-install.ini', 'installation.lease'}:
        raise RuntimeError('The uninstaller did not finish removing its own wrapper files.')
    if shortcuts.exists() and any(shortcuts.iterdir()):
        raise RuntimeError('Normal uninstall left its Start-menu entries.')
    after = {p.relative_to(library).as_posix(): sha(p)
             for p in library.rglob('*') if p.is_file()}
    if after != before:
        raise RuntimeError('Maintenance changed external user-library bytes.')
    if (recovery[0] / 'app/foreign-note.txt').read_bytes() != b'user note must survive repair':
        raise RuntimeError('Uninstall removed retained recovery data.')
    result = dict(schema=1, status='PASS', source_commit=record['source_commit'],
        setup_sha256=record['setup_sha256'],
        bundle_manifest_sha256=record['bundle_manifest_sha256'],
        actual_inno_install=True, actual_offline_runtime_bootstrap=True,
        per_user_start_menu=True, per_user_repair_uninstall_registration=True,
        fresh_shortcut_collision_refused=True, uninstaller_wrapper_removed=True,
        native_launcher_prelaunch_lease=True, live_job_preserved=True,
        repair_retains_modified_and_foreign_files=True, actual_repair=True,
        actual_uninstall=True, populated_library_bytes_preserved=True,
        authenticode_verified=False, nvda_verified=False,
        unprivileged_account_qualification='NOT_RUN',
        native_network_trace='NOT_RUN', release_status='unsigned-private-candidate')
    if approve_local_native_download:
        result['local_native_preparation'] = dict(schema=1,
            fresh_without_consent_refused=True, approved_original_acquisition=True,
            repair_reused_exact_owned_runtime=True, repair_download_requested=False,
            damaged_native_refused_without_consent=True, approved_damaged_native_repaired=True,
            damaged_native_retained_in_recovery=True, observations=preparation)
    (report / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return result


def uninstall_residual_diagnostics(root, report):
    """Record bounded metadata after failure; never follow a residual link."""
    def kind(path):
        try:
            info = path.lstat()
        except FileNotFoundError:
            return 'absent'
        except OSError as error:
            return 'error:' + type(error).__name__
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & 0x400):
            return 'link-or-reparse'
        return 'directory' if stat.S_ISDIR(info.st_mode) else 'file-or-other'

    result = dict(schema=1, diagnostic_only=True, root=kind(root),
                  app='not-inspected', maintenance='not-inspected',
                  top_level_names=[], names_truncated=False,
                  name_text_truncated=False)
    try:
        result['registry_present'] = registry() is not None
    except Exception as error:
        result['registry_error'] = type(error).__name__
    if result['root'] == 'directory':
        result['app'] = kind(root / 'app')
        result['maintenance'] = kind(root / 'maintenance')
        try:
            with os.scandir(root) as entries:
                for entry in entries:
                    if len(result['top_level_names']) == 32:
                        result['names_truncated'] = True
                        break
                    result['top_level_names'].append(entry.name[:128])
                    result['name_text_truncated'] |= len(entry.name) > 128
            result['top_level_names'].sort()
        except OSError as error:
            result['inventory_error'] = type(error).__name__
    raw = json.dumps(result, ensure_ascii=True, sort_keys=True) + '\n'
    try:
        with (report / 'uninstall-residual.json').open('x', encoding='utf-8') as stream:
            stream.write(raw)
    except OSError:
        pass
    try:
        print(raw, end='', flush=True)
    except (OSError, UnicodeError):
        pass
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--setup', type=Path, required=True)
    parser.add_argument('--build-evidence', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--approve-local-native-download', action='store_true',
                        help='Explicitly qualify fresh local acquisition, default refusal and exact repair reuse.')
    args = parser.parse_args()
    print(json.dumps(probe(args.setup.absolute(), args.build_evidence.absolute(),
        args.work.absolute(), args.report.absolute(),
        approve_local_native_download=args.approve_local_native_download), indent=2))


if __name__ == '__main__':
    main()
