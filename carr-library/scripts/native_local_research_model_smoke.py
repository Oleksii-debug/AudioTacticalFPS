"""Bounded Windows Qwen3 source-route proof; at most two original model POSTs.

This source-mode harness preserves the ordinary controller, registered native
research action, provider and returned bytes. It is not an installer, fresh
semantic qualification, physical keyboard test or human screen-reader review.
"""
from argparse import ArgumentParser
from contextlib import contextmanager, nullcontext
from dataclasses import asdict
from hashlib import sha256
import http.client
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from threading import Event, Lock, Thread, get_ident
from time import monotonic, sleep
import traceback
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
MAX_POSTS = 2
MAX_REQUEST = 512 * 1024
MAX_RESPONSE = 4 * 1024 * 1024
ACQUISITION_SECONDS = 900
PROOF_SECONDS = 1200
GUI_SECONDS = 780
STOP_SECONDS = 30
CANCEL_REASON = 'Provider operation cancelled; reconcile any possible charge before retrying.'
CONTROLLER_SHA256 = '561c58146e4bc77fef4bd65e0d72852cb484c3943512aa97c82c1ac8efce6338'
PROFILE_SHA256 = '910267791d67acffc24eb36ea344fc44de4acf7e6b6e6ae32eddefd7c56905c0'
LOCK_SHA256 = '1211721f33f9621485fb8c2de164ff0d96484889e926138c42b90354abac9c10'
MODEL = 'qwen3-4b-instruct-2507-q8_0'
ENDPOINT = 'http://127.0.0.1:18089/v1'
FIXTURE = 'The synthetic reed observation lasted 37 minutes. No temperature was recorded.'
QUESTION = 'Скільки хвилин тривало спостереження?'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, 'Duplicate proof JSON member.')
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Non-finite proof JSON.')))


def first_bytes(path, raw, maximum):
    require(type(raw) is bytes and len(raw) <= maximum, 'Proof bytes exceed their fixed bound.')
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {'file': path.name, 'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}


def first_json(path, value, maximum=4 * 1024 * 1024):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                      allow_nan=False) + '\n').encode('utf-8')
    return first_bytes(path, raw, maximum)


def source_identity(expected):
    require(type(expected) is str and re.fullmatch('[0-9a-f]{40}', expected),
            'An exact source commit is required.')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    require(actual == expected, 'The proof checkout is not the expected source.')
    subprocess.check_call(['git', 'diff', '--exit-code', 'HEAD', '--', 'src', 'scripts',
                           'tests', 'packaging', 'pyproject.toml', '../.github/workflows'], cwd=ROOT)
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'The application must remain uninstalled for this source proof.')
    paths = ('packaging/setup_local_research_model.py',
        'packaging/research-model-setup/source-lock.json',
        'src/carr_library/research/local_model_profile.py',
        'src/carr_library/research/local_answers.py',
        'src/carr_library/ui/research_answers.py',
        'src/carr_library/ui/desktop_app.py', 'src/carr_library/providers.py',
        'src/carr_library/audio/capture_process.py', 'scripts/ci_check.py',
        'tests/ui/native_local_research_smoke.py',
        'tests/ui/native_federated_provider_smoke.py',
        'tests/ui/probe_literature_matrix_providers.py',
        'scripts/native_local_research_model_smoke.py')
    hashes = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in paths}
    require(hashes[paths[0]] == CONTROLLER_SHA256
            and hashes[paths[1]] == LOCK_SHA256
            and hashes[paths[2]] == PROFILE_SHA256,
            'The approved research setup source identity changed.')
    return {'source_commit': actual, 'source_sha256': hashes,
            'application_installed': False}


def native_prerequisites(directory):
    """Read the unchanged early zero-model bilingual native receipts."""
    sources = {
        'carr_library.research.local_answers': 'src/carr_library/research/local_answers.py',
        'carr_library.ui.research_answers': 'src/carr_library/ui/research_answers.py',
        'carr_library.ui.desktop_app': 'src/carr_library/ui/desktop_app.py',
    }
    hashes = {name: sha256((ROOT / path).read_bytes()).hexdigest() for name, path in sources.items()}
    probe = sha256((ROOT / 'tests/ui/native_local_research_smoke.py').read_bytes()).hexdigest()
    records = {}
    for language in ('en', 'uk'):
        path = directory / ('native-' + language + '.json')
        require(path.is_file() and 0 < path.stat().st_size <= 2 * 1024 * 1024,
                'A required native prerequisite is missing or oversized.')
        raw = path.read_bytes()
        value = decode(raw)
        require(value.get('status') == 'PASS' and value.get('language') == language
                and value.get('platform') == 'Windows' and value.get('windows_native') == 'PASS'
                and value.get('model_transport') == 'SYNTHETIC_NO_NETWORK'
                and value.get('actual_model') == 'NOT_RUN_BY_THIS_PROBE'
                and value.get('errors') == [] and bool(value.get('checks'))
                and value.get('probe_sha256') == probe and value.get('source_sha256') == hashes
                and value.get('physical_keyboard') == 'NOT_RUN' and value.get('nvda') == 'NOT_RUN',
                'The required early native proof is not an exact current zero-model pass.')
        records[language] = {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
    return records


def load_controller():
    path = ROOT / 'packaging/setup_local_research_model.py'
    require(sha256(path.read_bytes()).hexdigest() == CONTROLLER_SHA256,
            'The approved controller changed.')
    spec = importlib.util.spec_from_file_location('_fixed_research_setup_proof', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module._windows()
    lock, raw = module.inputs()
    require(module.LOCK_SHA256 == LOCK_SHA256 and sha256(raw).hexdigest() == LOCK_SHA256,
            'The ordinary controller does not bind the approved source lock.')
    return module



def stop_confirmed(row, clicked_at):
    times = (row.get('sent_at'), clicked_at, row.get('finished'))
    return (row.get('sent') is True and row.get('status') == 'ERROR'
            and row.get('error_type') == 'ProviderError' and row.get('error') == CANCEL_REASON
            and row.get('cancelled_observed') is True
            and all(type(value) in (int, float) and math.isfinite(value) for value in times)
            and times[0] <= times[1] <= times[2] and times[2] - times[1] <= STOP_SECONDS)



SERVER_SHA256 = '9691cccc62823a54330bae6564d3ad6a8df20d8cfe0361f49f8a56921ae77699'
SERVER_BYTES = 5690880
FIREWALL_SECONDS = 45
LEGACY_POWERSHELL_MODULES = r"""
$ErrorActionPreference = 'Stop'
$res11ModuleHome = [IO.Path]::Combine($env:SystemRoot, 'System32\WindowsPowerShell\v1.0')
if (![IO.Path]::IsPathRooted($env:SystemRoot) -or $PSHOME -ine $res11ModuleHome -or
    $PSVersionTable.PSEdition -cne 'Desktop' -or $PSVersionTable.PSVersion.Major -ne 5 -or
    $PSVersionTable.PSVersion.Minor -ne 1 -or ![Environment]::Is64BitProcess) {
    throw 'The native helper requires the existing system Windows PowerShell 5.1 x64'
}
$res11StartupModulePath = $env:PSModulePath
$res11SystemModuleRoot = [IO.Path]::Combine($res11ModuleHome, 'Modules')
$env:PSModulePath = $res11SystemModuleRoot
$res11BuiltinManifestNames = @('Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management')
$res11ModuleRecords = @()
foreach ($res11ModuleName in @('Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management','CimCmdlets','NetSecurity')) {
    $res11ModuleBase = [IO.Path]::Combine($res11SystemModuleRoot, $res11ModuleName)
    $res11ModuleManifest = [IO.Path]::Combine($res11ModuleBase, $res11ModuleName + '.psd1')
    if (![IO.File]::Exists($res11ModuleManifest)) { throw 'A required absolute system module manifest is missing' }
    $res11Imported = @(Import-Module -Name $res11ModuleManifest -PassThru -ErrorAction Stop)
    $res11IsBuiltinManifest = $res11BuiltinManifestNames -ccontains $res11ModuleName
    $res11ExpectedModuleBase = $res11ModuleBase
    if ($res11IsBuiltinManifest) { $res11ExpectedModuleBase = $res11ModuleHome }
    if ($res11Imported.Count -ne 1 -or $res11Imported[0].Name -cne $res11ModuleName -or
        $res11Imported[0].ModuleBase -ine $res11ExpectedModuleBase) {
        throw 'A native helper module resolved outside its absolute system module directory'
    }
    if ($res11IsBuiltinManifest -and ([string]$res11Imported[0].ModuleType -cne 'Manifest' -or
        $res11Imported[0].Path -ine $res11ModuleManifest)) {
        throw 'A native builtin module did not retain its exact absolute system manifest'
    }
    $res11ModuleRecords += [pscustomobject]@{
        name=[string]$res11Imported[0].Name;version=[string]$res11Imported[0].Version;
        module_base=[string]$res11Imported[0].ModuleBase;manifest=$res11ModuleManifest
    }
}
$res11CommandOwners = [ordered]@{
    'Get-FileHash'='Microsoft.PowerShell.Utility';'ConvertTo-Json'='Microsoft.PowerShell.Utility';
    'ConvertFrom-Json'='Microsoft.PowerShell.Utility';'Compare-Object'='Microsoft.PowerShell.Utility';
    'Sort-Object'='Microsoft.PowerShell.Utility';'Select-Object'='Microsoft.PowerShell.Utility';
    'Get-Item'='Microsoft.PowerShell.Management';'Get-Content'='Microsoft.PowerShell.Management';
    'Test-Path'='Microsoft.PowerShell.Management';'Join-Path'='Microsoft.PowerShell.Management';
    'Get-CimInstance'='CimCmdlets';'Get-NetFirewallProfile'='NetSecurity';
    'Set-NetFirewallProfile'='NetSecurity';'Get-NetFirewallRule'='NetSecurity';
    'Get-NetFirewallApplicationFilter'='NetSecurity';'New-NetFirewallRule'='NetSecurity';
    'Remove-NetFirewallRule'='NetSecurity'
}
$res11CommandRecords = @()
foreach ($res11Owner in $res11CommandOwners.GetEnumerator()) {
    $res11Command = @(Get-Command -Name $res11Owner.Key -CommandType Cmdlet,Function -ErrorAction Stop)
    $res11ExpectedBase = [IO.Path]::Combine($res11SystemModuleRoot, $res11Owner.Value)
    $res11ExpectedManifest = [IO.Path]::Combine($res11ExpectedBase, $res11Owner.Value + '.psd1')
    $res11IsBuiltinManifest = $res11BuiltinManifestNames -ccontains $res11Owner.Value
    if ($res11IsBuiltinManifest) { $res11ExpectedBase = $res11ModuleHome }
    if ($res11Command.Count -ne 1 -or $res11Command[0].ModuleName -cne $res11Owner.Value -or
        $null -eq $res11Command[0].Module -or $res11Command[0].Module.ModuleBase -ine $res11ExpectedBase) {
        throw 'A required native helper command did not resolve to its exact system module'
    }
    if ($res11IsBuiltinManifest -and ([string]$res11Command[0].Module.ModuleType -cne 'Manifest' -or
        $res11Command[0].Module.Path -ine $res11ExpectedManifest)) {
        throw 'A required native command did not retain its exact absolute builtin manifest'
    }
    $res11CommandRecords += [pscustomobject]@{
        name=[string]$res11Command[0].Name;command_type=[string]$res11Command[0].CommandType;
        module_name=[string]$res11Command[0].ModuleName;
        module_base=[string]$res11Command[0].Module.ModuleBase
    }
}
$res11NativeModuleContext = [ordered]@{
    schema='carr-native-legacy-powershell-modules/1';status='MODULES_RESOLVED';
    powershell_version=[string]$PSVersionTable.PSVersion;edition=[string]$PSVersionTable.PSEdition;
    powershell_home=[string]$PSHOME;module_root=$res11SystemModuleRoot;
    module_path_at_script_start=$res11StartupModulePath;effective_module_path=$env:PSModulePath;
    modules=$res11ModuleRecords;commands=$res11CommandRecords;
    firewall_operations=0;model_calls=0;proof_scope='READ_ONLY_COMMAND_RESOLUTION'
}
"""



def legacy_powershell_environment(inherited):
    """Give only this legacy child the system module path, never the pwsh path."""
    roots = [value for name, value in inherited.items() if name.casefold() == 'systemroot']
    require(len(roots) == 1 and type(roots[0]) is str and Path(roots[0]).is_absolute()
            and not any(character in roots[0] for character in (';', '\0', '\r', '\n')),
            'The legacy helper requires one absolute system root.')
    home = Path(roots[0]) / 'System32/WindowsPowerShell/v1.0'
    environment = {name: value for name, value in inherited.items()
                   if name.casefold() != 'psmodulepath'}
    environment['PSModulePath'] = str(home / 'Modules')
    context = {'schema': 'carr-native-legacy-powershell-environment/1',
        'scope': 'HELPER_CHILD_ONLY', 'executable': str(home / 'powershell.exe'),
        'inherited_module_paths': {name: value for name, value in inherited.items()
                                   if name.casefold() == 'psmodulepath'},
        'requested_module_path': environment['PSModulePath'],
        'parent_environment_modified': False}
    return home / 'powershell.exe', environment, context


def legacy_module_preflight(directory):
    """Resolve system commands read-only before acquisition; no firewall call."""
    executable, environment, context = legacy_powershell_environment(os.environ)
    first_json(directory / 'legacy-module-environment.json', context, 65536)
    receipt_path = directory / 'legacy-modules.json'
    environment['CARR_PROOF_MODULE_RECEIPT'] = str(receipt_path)
    script = LEGACY_POWERSHELL_MODULES + r"""
$raw = ([Text.UTF8Encoding]::new($false)).GetBytes(($res11NativeModuleContext | ConvertTo-Json -Depth 8) + [Environment]::NewLine)
$stream = [IO.File]::Open($env:CARR_PROOF_MODULE_RECEIPT, [IO.FileMode]::CreateNew,
                         [IO.FileAccess]::Write, [IO.FileShare]::None)
try { $stream.Write($raw,0,$raw.Length); $stream.Flush($true) } finally { $stream.Dispose() }
"""
    process = {'schema': 'carr-native-legacy-module-process/1', 'status': 'FAIL',
        'proof_scope': 'READ_ONLY_COMMAND_RESOLUTION', 'hard_seconds': FIREWALL_SECONDS,
        'model_calls': 0, 'firewall_operations': 0, 'automatic_retry': False}
    started = monotonic()
    try:
        with (directory / 'legacy-modules-stdout.txt').open('xb') as stdout, (
                directory / 'legacy-modules-stderr.txt').open('xb') as stderr:
            completed = subprocess.run([str(executable), '-NoProfile', '-NonInteractive', '-Command', script],
                env=environment, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                check=False, timeout=FIREWALL_SECONDS)
        process['original_exit_code'] = completed.returncode
        require(completed.returncode == 0, 'The read-only legacy system module bootstrap failed.')
        require(receipt_path.is_file() and not receipt_path.is_symlink()
                and 0 < receipt_path.stat().st_size <= 65536, 'The legacy module receipt is absent or oversized.')
        raw = receipt_path.read_bytes()
        value = decode(raw)
        require(type(value) is dict and value.get('schema') == 'carr-native-legacy-powershell-modules/1'
                and value.get('status') == 'MODULES_RESOLVED'
                and value.get('edition') == 'Desktop'
                and type(value.get('powershell_version')) is str and value['powershell_version'].startswith('5.1.')
                and value.get('module_root') == context['requested_module_path']
                and value.get('effective_module_path') == context['requested_module_path']
                and value.get('proof_scope') == 'READ_ONLY_COMMAND_RESOLUTION'
                and value.get('firewall_operations') == 0 and value.get('model_calls') == 0
                and type(value.get('modules')) is list and len(value['modules']) == 4
                and type(value.get('commands')) is list and len(value['commands']) == 17,
                'The read-only legacy module receipt does not bind the fixed helper.')
        process['status'] = 'PASS'
        return {'proof_scope': 'READ_ONLY_COMMAND_RESOLUTION', 'model_calls': 0,
            'firewall_operations': 0, 'receipt_bytes': len(raw),
            'receipt_sha256': sha256(raw).hexdigest(), 'resolved_modules': value}
    except BaseException as error:
        process.update(error_type=type(error).__name__, error=str(error))
        raise
    finally:
        process['elapsed_seconds'] = monotonic() - started
        first_json(directory / 'legacy-module-process.json', process, 65536)


FIREWALL_SCRIPT = LEGACY_POWERSHELL_MODULES + r"""
$ErrorActionPreference = 'Stop'
$stage = $env:CARR_PROOF_FIREWALL_STAGE
$phase = $env:CARR_PROOF_FIREWALL_PHASE
$directory = $env:CARR_PROOF_FIREWALL_DIRECTORY
$program = $env:CARR_PROOF_FIREWALL_PROGRAM
$name = $env:CARR_PROOF_FIREWALL_NAME
if ($stage -notin @('install','after','cleanup') -or $phase -notin @('worker','supervisor') -or
    $name -cnotmatch '^RES11-qwen3-native-[0-9a-f]{32}$' -or
    ![IO.Path]::IsPathRooted($program) -or [IO.Path]::GetFileName($program) -cne 'llama-server.exe') {
    throw 'Invalid fixed native firewall operation'
}
function Write-First([string]$filename, $value) {
    $raw = ([Text.UTF8Encoding]::new($false)).GetBytes(($value | ConvertTo-Json -Depth 8) + [Environment]::NewLine)
    $stream = [IO.File]::Open((Join-Path $directory $filename), [IO.FileMode]::CreateNew,
                             [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $stream.Write($raw,0,$raw.Length); $stream.Flush($true) } finally { $stream.Dispose() }
}
function Profiles {
    $rows = @(Get-NetFirewallProfile | ForEach-Object {
        [pscustomobject]@{Name=[string]$_.Name;Enabled=[string]$_.Enabled}
    })
    if ($rows.Count -ne 3 -or @($rows.Name | Sort-Object -Unique).Count -ne 3 -or
        @($rows | Where-Object {$_.Name -notin @('Domain','Private','Public') -or $_.Enabled -notin @('True','False')}).Count -ne 0) {
        throw 'Unexpected firewall profile inventory'
    }
    return $rows
}
function Active-Rule {
    $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $name -ErrorAction Stop)
    $filters = @($active | Get-NetFirewallApplicationFilter | Select-Object -ExpandProperty Program)
    if ($active.Count -ne 1 -or $filters.Count -ne 1 -or $filters[0] -ine $program -or
        @($active | Where-Object {$_.Enabled -ne 'True' -or $_.Direction -ne 'Outbound' -or $_.Action -ne 'Block' -or $_.Profile -ne 'Any'}).Count -ne 0 -or
        @(Get-NetFirewallProfile -PolicyStore ActiveStore | Where-Object {$_.Enabled -ne 'True'}).Count -ne 0) {
        throw 'The exact native outbound block is not active'
    }
    return @{status='PASS';programs=@($program);rules=@($name);scope='one authenticated owned llama-server executable';attempt_measurement='NOT_MEASURED'}
}
if ($stage -eq 'install') {
    if (@(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
        throw 'A pre-existing firewall name must not be adopted'
    }
    $file = Get-Item -LiteralPath $program -ErrorAction Stop
    if ($file.Length -ne 5690880 -or (Get-FileHash -LiteralPath $program -Algorithm SHA256).Hash.ToLowerInvariant() -cne
        '9691cccc62823a54330bae6564d3ad6a8df20d8cfe0361f49f8a56921ae77699') {
        throw 'The isolated native executable is not the approved b6000 server'
    }
    $profiles = @(Profiles)
    Write-First 'firewall-profiles-before.json' $profiles
    Write-First 'firewall-owned.json' @{
        schema='carr-native-research-firewall-owner/1';name=$name;program=$program;
        server_sha256='9691cccc62823a54330bae6564d3ad6a8df20d8cfe0361f49f8a56921ae77699';
        source_lock_sha256='1211721f33f9621485fb8c2de164ff0d96484889e926138c42b90354abac9c10'
    }
    Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled True
    New-NetFirewallRule -Name $name -DisplayName $name -Direction Outbound -Action Block -Profile Any -Program $program -Enabled True | Out-Null
    Write-First 'firewall-before.json' (Active-Rule)
} elseif ($stage -eq 'after') {
    Write-First 'firewall-after.json' (Active-Rule)
} else {
    $liveness = [ordered]@{status='UNKNOWN';processes=@();error=$null}
    try {
        $processes = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='llama-server.exe'" -ErrorAction Stop)
        if (@($processes | Where-Object {[string]::IsNullOrWhiteSpace($_.ExecutablePath)}).Count -ne 0) {
            throw 'Cannot resolve a potentially live native server path'
        }
        $matching = @($processes | Where-Object {$_.ExecutablePath -ieq $program})
        $liveness.processes = @($matching | Select-Object ProcessId,ExecutablePath)
        if ($matching.Count -ne 0) { throw 'The owned native executable is still alive' }
        $liveness.status = 'QUIESCENT'
        Write-First ('firewall-cleanup-liveness-' + $phase + '.json') $liveness
        $profiles = @(Get-Content -LiteralPath (Join-Path $directory 'firewall-profiles-before.json') -Raw | ConvertFrom-Json)
        if ($profiles.Count -ne 3 -or @($profiles.Name | Sort-Object -Unique).Count -ne 3 -or
            @($profiles | Where-Object {$_.Name -notin @('Domain','Private','Public') -or $_.Enabled -notin @('True','False')}).Count -ne 0) {
            throw 'Cannot restore an unbound original firewall profile inventory'
        }
        $owned = @(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue)
        if ($owned.Count -gt 0) {
            $filters = @($owned | Get-NetFirewallApplicationFilter | Select-Object -ExpandProperty Program)
            if ($owned.Count -ne 1 -or $filters.Count -ne 1 -or $filters[0] -ine $program -or
                @($owned | Where-Object {$_.Direction -ne 'Outbound' -or $_.Action -ne 'Block' -or $_.Profile -ne 'Any'}).Count -ne 0) {
                throw 'Refusing to remove unrelated firewall state'
            }
            $owned | Remove-NetFirewallRule
        }
        if (@(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue).Count -ne 0) { throw 'Owned firewall rule remains' }
        foreach ($profile in $profiles) { Set-NetFirewallProfile -Name $profile.Name -Enabled $profile.Enabled }
        if (@(Compare-Object ($profiles | Sort-Object Name) (@(Profiles) | Sort-Object Name) -Property Name,Enabled).Count -ne 0) {
            throw 'Firewall profile restoration failed'
        }
        Write-First ('firewall-cleanup-' + $phase + '.json') @{status='PASS';name=$name;program=$program;owned_program_quiescent=$true}
    } catch {
        $message = $_.Exception.Message
        if (!(Test-Path -LiteralPath (Join-Path $directory ('firewall-cleanup-liveness-' + $phase + '.json')))) {
            $liveness.status = 'UNCONFIRMED'; $liveness.error = $message
            Write-First ('firewall-cleanup-liveness-' + $phase + '.json') $liveness
        }
        Write-First ('firewall-cleanup-' + $phase + '.json') @{
            status='NOT_RESTORED';name=$name;program=$program;error=$message;
            reason='Keep any remaining owned isolation until confirmed cleanup or runner teardown.'
        }
        throw
    }
}
"""


class NativeFirewall:
    """One fixed verified native executable; never adopt or kill any process."""
    def __init__(self, directory, program, name=None):
        self.directory, self.program = directory, Path(program).absolute()
        self.name = name or ('RES11-qwen3-native-' + uuid4().hex)
        require(re.fullmatch('RES11-qwen3-native-[0-9a-f]{32}', self.name)
                and self.program.name == 'llama-server.exe', 'Invalid owned firewall identity.')

    def operate(self, stage, phase='worker'):
        require(stage in ('install', 'after', 'cleanup') and phase in ('worker', 'supervisor'),
                'Invalid bounded firewall action.')
        executable, environment, context = legacy_powershell_environment(os.environ)
        environment.update(CARR_PROOF_FIREWALL_STAGE=stage, CARR_PROOF_FIREWALL_PHASE=phase,
            CARR_PROOF_FIREWALL_DIRECTORY=str(self.directory),
            CARR_PROOF_FIREWALL_PROGRAM=str(self.program), CARR_PROOF_FIREWALL_NAME=self.name)
        first_json(self.directory / ('firewall-helper-' + stage + '-' + phase + '.json'),
                   dict(context, stage=stage, phase=phase), 65536)
        subprocess.run([str(executable), '-NoProfile', '-NonInteractive', '-Command', FIREWALL_SCRIPT],
            env=environment, stdin=subprocess.DEVNULL, check=True, timeout=FIREWALL_SECONDS)

    def install(self):
        require(self.program.is_file() and not self.program.is_symlink()
                and self.program.stat().st_size == SERVER_BYTES
                and sha256(self.program.read_bytes()).hexdigest() == SERVER_SHA256,
                'Only the authenticated owned server may receive a native firewall rule.')
        self.operate('install')
        self.active_receipt('firewall-before.json')

    def active_receipt(self, name):
        value = decode((self.directory / name).read_bytes())
        require(value.get('status') == 'PASS' and value.get('programs') == [str(self.program)]
                and value.get('rules') == [self.name]
                and value.get('attempt_measurement') == 'NOT_MEASURED',
                'The native firewall receipt does not bind the owned executable.')
        return value

    def after(self):
        self.operate('after')
        return self.active_receipt('firewall-after.json')

    def cleanup(self, phase):
        self.operate('cleanup', phase)
        value = decode((self.directory / ('firewall-cleanup-' + phase + '.json')).read_bytes())
        require(value.get('status') == 'PASS' and value.get('name') == self.name
                and value.get('program') == str(self.program)
                and value.get('owned_program_quiescent') is True,
                'The owned native firewall cleanup was not confirmed.')
        return value

    @classmethod
    def recover(cls, directory):
        """One bounded cleanup after the existing supervisor has joined its child family."""
        owner_path = directory / 'firewall-owned.json'
        if not owner_path.exists():
            require(not (directory / 'firewall-before.json').exists(),
                    'The native firewall ownership receipt was lost; isolation must remain in place.')
            return {'status': 'NOT_NEEDED', 'reason': 'No owned native firewall state was created.'}
        require(not owner_path.is_symlink() and 0 < owner_path.stat().st_size <= 65536,
                'Invalid owned firewall receipt.')
        value = decode(owner_path.read_bytes())
        require(type(value) is dict and set(value) == {
            'schema', 'name', 'program', 'server_sha256', 'source_lock_sha256'}
            and value['schema'] == 'carr-native-research-firewall-owner/1'
            and value['server_sha256'] == SERVER_SHA256 and value['source_lock_sha256'] == LOCK_SHA256
            and type(value['name']) is str and type(value['program']) is str
            and Path(value['program']).is_absolute(), 'Refusing unrelated firewall recovery.')
        argv = decode((directory / 'actual-server-argv.json').read_bytes())
        require(type(argv.get('command')) is list and bool(argv['command'])
                and argv['command'][0] == value['program'],
                'Owned firewall recovery does not match the recorded actual controller path.')
        firewall = cls(directory, value['program'], value['name'])
        completed = directory / 'firewall-cleanup-worker.json'
        if completed.is_file():
            prior = decode(completed.read_bytes())
            if prior.get('status') == 'PASS':
                require(prior.get('name') == firewall.name
                        and prior.get('program') == str(firewall.program)
                        and prior.get('owned_program_quiescent') is True,
                        'The prior firewall cleanup binds another owner.')
                return {'status': 'ALREADY_RESTORED', 'first_worker_cleanup': prior}
        return firewall.cleanup('supervisor')


class OriginalCalls:
    """Pass-through observation; never manufacture or normalize a response."""
    def __init__(self, directory):
        self.directory, self.lock = directory, Lock()
        self.calls, self.approvals, self.violations = [], [], []
        self.active, self.thread = None, None
        self.second_sent = Event()
        self.second_finished = Event()

    def begin(self, profile, route, body, headers):
        from carr_library.research.local_model_profile import matches_profile
        require(matches_profile(profile) and profile.credential_ref is None
                and route == '/chat/completions' and headers == {},
                'The proof only permits its fixed local research route without credentials.')
        require(type(body) is bytes and 0 < len(body) <= MAX_REQUEST,
                'The original request exceeds its budget.')
        parsed = decode(body)
        require(parsed.get('model') == MODEL and parsed.get('stream') is False
                and type(parsed.get('max_tokens')) is int and parsed['max_tokens'] == 1536
                and parsed.get('response_format', {}).get('type') == 'json_object',
                'The original request differs from the fixed research wire limits.')
        with self.lock:
            if self.active is not None or len(self.calls) >= MAX_POSTS:
                self.violations.append('A concurrent or third POST was attempted.')
                raise ValueError(self.violations[-1])
            number = len(self.calls) + 1
            row = {'ordinal': number, 'profile': asdict(profile), 'route': route,
                'started': monotonic(), 'status': 'RUNNING', 'sent': False,
                'request': first_bytes(self.directory / ('request-' + str(number) + '.json'),
                                       body, MAX_REQUEST)}
            self.calls.append(row)
            self.active, self.thread = row, get_ident()
            return row

    def sent(self, connection, method, url, body):
        if method != 'POST':
            return
        with self.lock:
            row = self.active
            require(row is not None and self.thread == get_ident()
                    and method == 'POST' and url == '/v1/chat/completions'
                    and type(body) is bytes
                    and sha256(body).hexdigest() == row['request']['sha256']
                    and not row['sent'], 'Unexpected or repeated HTTP submission.')
            peer = connection.sock.getpeername()
            require(peer[0] == '127.0.0.1' and peer[1] == 18089,
                    'The submitted request did not use the fixed numeric loopback endpoint.')
            row.update(sent=True, sent_at=monotonic(), peer=[peer[0], peer[1]])
            first_json(self.directory / ('sent-' + str(row['ordinal']) + '.json'), row)
            if row['ordinal'] == 2:
                self.second_sent.set()

    def retain(self, stage, action):
        """Record observer failure without changing an already returned result."""
        try:
            return action()
        except Exception as error:
            self.violations.append(stage + ': ' + type(error).__name__ + ': ' + str(error))
            return None

    def finish(self, row, *, response=None, error=None, cancelled=False):
        with self.lock:
            require(self.active is row and self.thread == get_ident(), 'Original call ownership changed.')
            try:
                if response is not None:
                    row.update(status='RETURNED_ORIGINAL_BYTES', original_response_retained=False)
                    row['response'] = first_bytes(
                        self.directory / ('response-' + str(row['ordinal']) + '.json'),
                        response, MAX_RESPONSE)
                    row['original_response_retained'] = True
                else:
                    row.update(status='ERROR', error_type=type(error).__name__, error=str(error),
                               cancelled_observed=cancelled,
                               response='NOT_RETURNED_BY_ORDINARY_TRANSPORT')
            finally:
                row['finished'] = monotonic()
                self.active, self.thread = None, None
                if row['ordinal'] == 2:
                    self.second_finished.set()
                first_json(self.directory / ('call-' + str(row['ordinal']) + '.json'), row)

    @contextmanager
    def observing(self):
        from carr_library import providers
        perform = providers.ProviderGateway.perform
        post = providers.DirectTransport.post
        request = http.client.HTTPConnection.request
        observer = self

        def observed_perform(gateway, profile, proposal, **options):
            from carr_library.research.local_model_profile import matches_profile
            approval = options.get('approval')
            require(type(proposal) is providers.LocalResearchRequest and matches_profile(profile)
                    and type(approval) is providers.JobApproval
                    and approval.mode == 'LOCAL_ONLY' and approval.allow_loopback is True
                    and type(approval.max_calls) is int and approval.max_calls == 1
                    and type(approval.budget_micros) is int and approval.budget_micros == 0
                    and type(options.get('estimated_micros')) is int
                    and options['estimated_micros'] == 0,
                    'The native action did not obtain an ordinary one-call local approval.')
            row = {'approval': asdict(approval), 'operation_id': options['operation_id'],
                'profile_fingerprint': profile.fingerprint,
                'request_fingerprint': proposal.fingerprint(profile)}
            with observer.lock:
                require(len(observer.approvals) < MAX_POSTS, 'A third approved operation was attempted.')
                observer.approvals.append(row)
                number = len(observer.approvals)
            first_json(observer.directory / ('approval-' + str(number) + '.json'), row)
            try:
                return perform(gateway, profile, proposal, **options)
            finally:
                observer.retain('original ledger receipt', lambda: first_json(
                    observer.directory / ('ledger-' + str(number) + '.json'),
                    gateway.ledger.report(approval.job_id)))

        def observed_post(transport, profile, route, payload, headers, **options):
            row = observer.begin(profile, route, payload, headers)
            try:
                raw = post(transport, profile, route, payload, headers, **options)
            except BaseException as error:
                cancelled = observer.retain('cancellation observation',
                    lambda: bool(options.get('cancelled', lambda: False)()))
                observer.retain('original error receipt',
                    lambda: observer.finish(row, error=error, cancelled=cancelled is True))
                raise
            observer.retain('original response receipt', lambda: observer.finish(row, response=raw))
            return raw

        def observed_request(connection, method, url, body=None, headers=None, *, encode_chunked=False):
            result = request(connection, method, url, body=body,
                             headers={} if headers is None else headers, encode_chunked=encode_chunked)
            observer.retain('original submission receipt',
                lambda: observer.sent(connection, method, url, body))
            return result

        providers.ProviderGateway.perform = observed_perform
        providers.DirectTransport.post = observed_post
        http.client.HTTPConnection.request = observed_request
        try:
            yield self
        finally:
            providers.ProviderGateway.perform = perform
            providers.DirectTransport.post = post
            http.client.HTTPConnection.request = request


class OrdinaryServer:
    """Run the exact controller ownership/readiness path on one worker thread."""
    def __init__(self, controller, manifest, directory):
        self.controller, self.manifest, self.directory = controller, manifest, directory
        self.cancelled, self.ready = Event(), Event()
        self.process, self.result, self.error, self.ready_info = None, None, None, None
        self.argv, self.thread, self.firewall = None, None, None
        self.isolated = False

    def __enter__(self):
        original = self.controller.start_owned_process

        def observed_start(command, **options):
            require(self.process is None and self.argv is None, 'A second native server spawn was attempted.')
            expected = self.controller._command(Path(command[0]), self.manifest.parent)
            require(command == expected, 'The actual ordinary controller argv changed.')
            self.argv = list(command)
            first_json(self.directory / 'actual-server-argv.json', {
                'command': command, 'cwd': str(options['cwd']), 'environment': options['env']})
            self.firewall = NativeFirewall(self.directory, Path(command[0]))
            self.firewall.install()
            self.isolated = True
            self.process = original(command, **options)
            first_json(self.directory / 'owned-server-process.json', {'pid': self.process.pid})
            return self.process

        def ready(info):
            require(self.ready_info is None and self.process is not None
                    and info.get('pid') == self.process.pid
                    and info.get('model_alias') == MODEL
                    and info.get('endpoint') == 'http://127.0.0.1:18089'
                    and info.get('source_lock_sha256') == LOCK_SHA256,
                    'Ordinary readiness did not bind the owned verified process.')
            self.ready_info = dict(info)
            first_json(self.directory / 'ordinary-controller-readiness.json', info)
            self.ready.set()

        def run():
            try:
                self.result = self.controller.run(self.manifest, cancelled=self.cancelled.is_set,
                    on_ready=ready, diagnostics=lambda raw: first_bytes(
                        self.directory / 'retained-runtime-console.txt', raw, 256 * 1024))
            except BaseException as error:
                self.error = error

        self.controller.start_owned_process = observed_start
        self.original_start = original
        self.thread = Thread(target=run, name='ordinary-research-controller', daemon=True)
        self.thread.start()
        return self

    def await_ready(self):
        deadline = monotonic() + 390
        while not self.ready.wait(.05):
            if self.error is not None:
                raise self.error
            require(self.thread.is_alive(), 'The ordinary controller ended before readiness.')
            if monotonic() >= deadline:
                raise TimeoutError('Resource verification and ordinary readiness exceeded their proof allowance.')
        require(self.error is None and self.process.poll() is None,
                'The ordinary server exited during readiness.')

    def __exit__(self, kind, value, trace):
        try:
            self.cancelled.set()
            self.thread.join(timeout=60)
            quiet = (not self.thread.is_alive() and self.process is not None
                     and self.process.poll() is not None
                     and getattr(self.process, '_carr_family_quiescent', False) is True)
            receipt = {'status': 'PASS' if quiet and self.error is None else 'FAIL',
                'controller_thread_stopped': not self.thread.is_alive(),
                'process_pid': None if self.process is None else self.process.pid,
                'process_exit_code': None if self.process is None else self.process.poll(),
                'owned_family_quiescent': quiet, 'controller_result': self.result,
                'controller_error_type': None if self.error is None else type(self.error).__name__}
            firewall_error = None
            if self.firewall is not None:
                try:
                    if self.isolated:
                        require((self.directory / 'firewall-before.json').is_file()
                                and (self.directory / 'firewall-owned.json').is_file(),
                                'The active native firewall lost its ownership evidence.')
                    if (self.directory / 'firewall-before.json').is_file():
                        self.firewall.after()
                except BaseException as error:
                    firewall_error = error
                if not self.thread.is_alive() and (self.process is None or quiet):
                    try:
                        if (self.directory / 'firewall-owned.json').is_file():
                            self.firewall.cleanup('worker')
                    except BaseException as error:
                        if firewall_error is None:
                            firewall_error = error
                else:
                    first_json(self.directory / 'firewall-cleanup-worker.json', {
                        'status': 'NOT_RESTORED', 'name': self.firewall.name,
                        'program': str(self.firewall.program),
                        'reason': 'Owned process family is not confirmed quiescent.'})
            if firewall_error is not None:
                receipt.update(status='FAIL', firewall_error_type=type(firewall_error).__name__,
                               firewall_error=str(firewall_error))
            first_json(self.directory / 'ordinary-controller-cleanup.json', receipt)
            require(quiet and self.error is None and firewall_error is None,
                    'The ordinary model or owned firewall cleanup did not complete successfully.')
        finally:
            self.controller.start_owned_process = self.original_start


def run_native_route(output, recorder):
    import ctypes
    from types import SimpleNamespace
    import wx
    from carr_library.application import LibraryApp
    from carr_library.providers import ProfileStore
    from carr_library.research import local_answers, local_model_profile
    from carr_library.ui import desktop_app, research_answers
    from carr_library.ui.desktop_app import DesktopFrame
    from native_local_research_smoke import NativeMenuObserver
    args = SimpleNamespace(language='uk', report=output / 'native-route.json')
    require(sys.platform == 'win32', 'The actual native route requires Windows.')
    from native_federated_provider_smoke import validate_rows
    from probe_literature_matrix_providers import ROLES, observe
    uk = args.language == 'uk'
    labels = dict(
        title='Відповідь або підсумок за збереженими доказами' if uk else 'Answer or summarize saved evidence',
        question='Запитання або тема підсумку' if uk else 'Question or summary focus',
        task='Дослідницьке завдання' if uk else 'Research task',
        profile='Локальна модель для дослідження' if uk else 'Local research model',
        consent='Перегляньте точний локальний дослідницький запит' if uk else 'Review the exact local research request',
        request='Точні уривки, дозволені для цього локального запиту' if uk else 'Exact excerpts approved for this local request',
        result='Згенерована дослідницька чернетка та оригінальні докази' if uk else 'Generated research draft and original evidence',
        generated='згенероване судження, не перевірена цитата' if uk else 'generated reasoning, not a verified quotation',
        saving='Збереження згенерованої дослідницької нотатки' if uk else 'Saving generated research note',
        scope='Бібліотека й тема дослідження' if uk else 'Library and research topic',
    )
    checks, failures, timers = [], [], []
    calls = recorder.calls
    keyboard_events, button_events, native_providers, native_menus = [], [], [], []
    wx_menu_events, menu_cleanup = [], []
    state = dict(phase='consent-cancel', escaped=False, stopped=False, complete=False)
    menu_session = {}
    deadline = None
    frame = None

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS: ' + name, flush=True)

    def fail(message):
        failures.append(message)
        if frame:
            try:
                menu_cleanup.append(menu_observer.end_owned_menu(int(frame.GetHandle())))
            except Exception as exc:
                failures.append('Owned native menu cleanup: ' + str(exc))
        for window in wx.GetTopLevelWindows():
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        gui.ExitMainLoop()

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return False
    gui = ProbeApp(False)
    simulator = wx.UIActionSimulator()
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p
    window_pid = ctypes.windll.user32.GetWindowThreadProcessId
    window_pid.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    window_pid.restype = ctypes.c_uint32
    current_thread = ctypes.windll.kernel32.GetCurrentThreadId
    current_thread.restype = ctypes.c_uint32
    current_thread.argtypes = []
    menu_observer = NativeMenuObserver(ctypes.windll.user32, current_thread)

    def later(callback, milliseconds=25):
        def guarded():
            if failures:
                return
            try:
                callback()
            except BaseException:
                fail(traceback.format_exc())
        timers.append(wx.CallLater(milliseconds, guarded))

    def wait_for(predicate, action, description, seconds=15):
        stop = min(deadline, monotonic() + seconds)
        def poll():
            value = predicate()
            if value:
                action(value)
            elif monotonic() >= stop:
                raise TimeoutError('Waiting for ' + description)
            else:
                later(poll)
        later(poll)

    def dialog(title, field=None):
        return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
            and w.IsShown() and w.GetTitle() == title and (field is None or hasattr(w, field))
            and owned_foreground(w)), None)

    def owned_foreground(owner):
        handle, process = int(foreground() or 0), ctypes.c_uint32()
        return (bool(owner) and handle == int(owner.GetHandle())
                and window_pid(handle, ctypes.byref(process)) and process.value == os.getpid())

    def press(key, modifiers=wx.MOD_NONE, *, owner):
        if not owned_foreground(owner):
            raise AssertionError('Only the exact owned foreground window may receive a native key.')
        if not simulator.Char(key, modifiers):
            raise AssertionError('Windows refused a native keyboard event.')
        keyboard_events.append(dict(key=key, modifiers=modifiers, owner_hwnd=int(owner.GetHandle())))

    def tab_to(control, action, *, reverse=False, remaining=40):
        if not control or not control.IsEnabled() or not control.IsShownOnScreen():
            raise AssertionError('The native keyboard target is unavailable.')
        owner = wx.GetTopLevelParent(control)
        def move(_):
            if wx.Window.FindFocus() is control:
                action()
                return
            if remaining <= 0:
                raise AssertionError('Bounded native Tab navigation did not reach ' + control.GetName())
            previous = wx.Window.FindFocus()
            press(wx.WXK_TAB, wx.MOD_SHIFT if reverse else wx.MOD_NONE, owner=owner)
            wait_for(lambda: wx.Window.FindFocus() is not previous,
                lambda _: tab_to(control, action, reverse=reverse, remaining=remaining - 1),
                'native Tab focus transition')
        wait_for(lambda: owned_foreground(owner), move, 'owned native keyboard focus')

    def click(control):
        check('native enabled button: ' + control.GetLabel(), control.IsEnabled())
        receipt = dict(hwnd=int(control.GetHandle()), id=control.GetId(), observed=False)
        button_events.append(receipt)
        def observed(event):
            # Observe the real event produced by Space; never construct or
            # dispatch a command event to invoke the product handler.
            if not receipt['observed']:
                source = event.GetEventObject()
                check('native button event handled', event.GetId() == receipt['id']
                    and source is not None and int(source.GetHandle()) == receipt['hwnd'])
                receipt['observed'] = True
            event.Skip()
        control.Bind(wx.EVT_BUTTON, observed)
        tab_to(control, lambda: press(wx.WXK_SPACE, owner=wx.GetTopLevelParent(control)))

    def observe_control(label, control, name, *, role='text', value=None, readonly=False):
        target = dict(control=label, hwnd=int(control.GetHandle()), expected_name=name,
            expected_uia_role=ROLES[role][0], expected_msaa_role=ROLES[role][1], expected_focus=True)
        if value is not None:
            target.update(expected_value=value, expected_readonly=readonly, value_pattern='multiline')
        record = dict(state=label, status='FAIL', targets=[target], rows=[])
        native_providers.append(record)
        remaining = min(15, deadline - monotonic())
        if remaining <= 0:
            raise TimeoutError('No time remains for native provider observation.')
        record['rows'] = observe(gui, [target], remaining)
        if failures:
            raise AssertionError('\n'.join(failures))
        validate_rows([target], record['rows'])
        check(label + ': actual providers preserve native focus', wx.Window.FindFocus() is control)
        record['status'] = 'PASS'

    def absent(window):
        return not window or not window.IsShown()

    with nullcontext(str(output / 'synthetic-library-parent')) as tmp:
        app = LibraryApp(Path(tmp) / 'library')
        workspace = app.create_workspace('Synthetic research')
        topic = app.create_topic(workspace, 'Selected evidence')
        raw = FIXTURE
        app.add_text(workspace, 'Original edition', raw, edition='First')
        hit, = app.search(workspace, raw)
        evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Existing independent note')
        original = app.evidence(workspace, topic)[0]
        assets = {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.iterdir()}
        profile = local_model_profile.build_profile()
        ProfileStore(app.root / 'api-connections.json').save(profile)
        first_json(output / 'explicit-fixture-profile.json', asdict(profile))
        first_json(output / 'original-evidence.json', {
            'workspace': workspace, 'topic': topic, 'question': QUESTION,
            'source': raw, 'title': 'Original edition', 'edition': 'First',
            'original_note': original.note, 'source_asset_sha256': assets})

        frame = DesktopFrame(app, ui_language=args.language)
        frame.SetSize((1180, 900))
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()

        def ready():
            return not frame.working and not frame.busy

        def record_wx_menu(event, kind):
            if len(wx_menu_events) >= 512:
                raise AssertionError('The native wx menu event receipt exceeded its bound.')
            menu = event.GetMenu()
            observed = dict(kind=kind, phase=menu_session.get('phase'), identity=event.GetId(),
                target_wrapper_match=menu is not None and menu == menu_session.get('menu'),
                top_indices=[index for index in range(frame.menu_bar.GetMenuCount())
                             if frame.menu_bar.GetMenu(index) == menu])
            try:
                observed['hmenu'] = int(menu.GetHMenu()) if menu is not None and hasattr(menu, 'GetHMenu') else None
            except Exception as exc:
                observed['handle_error'] = str(exc)
            wx_menu_events.append(observed)

        def menu_opened_event(event):
            record_wx_menu(event, 'open')
            event.Skip()

        def menu_closed_event(event):
            record_wx_menu(event, 'close')
            event.Skip()

        def menu_highlight_event(event):
            record_wx_menu(event, 'highlight')
            event.Skip()

        frame.Bind(wx.EVT_MENU_OPEN, menu_opened_event)
        frame.Bind(wx.EVT_MENU_CLOSE, menu_closed_event)
        frame.Bind(wx.EVT_MENU_HIGHLIGHT_ALL, menu_highlight_event)

        def refresh_native_menu():
            receipt = menu_session['receipt']
            observed = menu_observer.snapshot(int(frame.GetHandle()), receipt['top_index'])
            if (observed['menu_bar'] != receipt['menu_bar'] or observed['menu'] != receipt['hmenu']):
                raise AssertionError('The exact native Academic menu identity changed.')
            history = receipt['native_observations']
            if not history or history[-1] != observed:
                if len(history) >= 256:
                    raise AssertionError('The native menu observation receipt exceeded its bound.')
                history.append(observed)
            active = (observed['in_menu'] and observed['menu_owner_hwnd'] == observed['owner_hwnd']
                and observed['foreground_hwnd'] == observed['owner_hwnd']
                and bool(observed['top_state'] & 0x80) and not observed['top_state'] & 0x3)
            highlighted = observed['highlighted']
            if len(highlighted) > 1:
                raise AssertionError('The native submenu reported multiple highlighted items.')
            # Each key continuation needs a fresh highlight from this exact
            # owned popup; an earlier observation must not authorize Return.
            receipt['highlighted'] = None
            if active:
                receipt['opened'] = True
            if active and highlighted:
                identity = highlighted[0]
                if identity not in menu_session['native_ids'] or identity not in observed['traversable']:
                    raise AssertionError('The native highlight belongs to an unknown or disabled command.')
                receipt['highlighted'] = menu_session['native_ids'][identity]
                if not receipt['highlights'] or receipt['highlights'][-1] != receipt['highlighted']:
                    receipt['highlights'].append(receipt['highlighted'])
            elif receipt['opened'] and not observed['in_menu']:
                receipt['closed'] = True
            return observed

        def await_menu(epoch, phase, predicate, action):
            def observed():
                if menu_session.get('epoch') != epoch or menu_session.get('phase') != phase:
                    raise AssertionError('An obsolete native menu continuation was delivered.')
                refresh_native_menu()
                if menu_session['receipt']['closed']:
                    raise AssertionError('The Academic menu closed before its exact command was selected.')
                return predicate()
            wait_for(observed, lambda _: action(), 'native Academic menu ' + phase)

        def invoke():
            binding = frame.keyboard_commands.bindings[research_answers.COMMAND_ID]
            check('shared command registry owns localized menu',
                binding.item.GetItemLabelText() == labels['title'] + '...')
            identity, menu = binding.item.GetId(), binding.item.GetMenu()
            check('research keyboard target is a concrete enabled native command',
                isinstance(identity, int) and identity not in (0, wx.ID_ANY, wx.ID_NONE, wx.ID_SEPARATOR)
                and binding.item.IsEnabled())
            positions = [index for index in range(frame.menu_bar.GetMenuCount())
                if frame.menu_bar.GetMenu(index) == menu]
            check('research command belongs to one native Academic menu', len(positions) == 1)
            caption = frame.menu_bar.GetMenuLabel(positions[0])
            check('both locales preserve the native Academic A mnemonic', '&a' in caption.casefold())
            # wxMSW 3.2.8 GetMSWId casts command IDs to unsigned short; menu
            # highlight events sign-extend the same WORD back to wx IDs.
            native_ids = {item.GetId() & 0xffff: item.GetId()
                          for item in menu.GetMenuItems() if not item.IsSeparator()}
            check('native Academic command IDs have no unsigned-short alias',
                len(native_ids) == sum(not item.IsSeparator() for item in menu.GetMenuItems()))
            initial = menu_observer.snapshot(int(frame.GetHandle()), positions[0])
            epoch = len(native_menus) + 1
            receipt = dict(epoch=epoch, caption=caption, target=identity, opened=False,
                closed=False, highlighted=None, selected=None, highlights=[],
                native_target=identity & 0xffff, top_index=positions[0],
                menu_bar=initial['menu_bar'], hmenu=initial['menu'], native_observations=[initial])
            native_menus.append(receipt)
            menu_session.update(epoch=epoch, phase='opening', menu=menu, receipt=receipt, native_ids=native_ids)

            def opened():
                check('Alt+A opened the actual Academic menu', receipt['opened'])
                entries = [item.GetId() for item in menu.GetMenuItems()
                    if not item.IsSeparator() and item.IsEnabled()]
                check('research command occurs once in a bounded native menu',
                    entries.count(identity) == 1 and len(entries) <= 64)
                check('native menu inventory preserves the complete enabled wx command order',
                    receipt['native_observations'][-1]['traversable'] == [entry & 0xffff for entry in entries])
                path = entries[:entries.index(identity) + 1]
                receipt['path'] = path
                def advance(position):
                    if position == len(path) - 1:
                        check('native menu highlight identifies the exact research command',
                            receipt['highlighted'] == identity)
                        receipt['selected'] = receipt['highlighted']
                        menu_session['phase'] = 'invoking'
                        def entered(value):
                            check('ordinary native research command handled', receipt['closed']
                                and receipt['selected'] == identity)
                            menu_session['phase'] = 'done'
                            question_dialog(value)
                        def closed_and_entered():
                            refresh_native_menu()
                            return dialog(labels['title'], 'question') if receipt['closed'] else None
                        wait_for(closed_and_entered, entered, 'question dialog')
                        press(wx.WXK_RETURN, owner=frame)
                        return
                    phase = 'down-' + str(position + 1)
                    menu_session['phase'] = phase
                    await_menu(epoch, phase, lambda: receipt['highlighted'] == path[position + 1],
                        lambda: advance(position + 1))
                    press(wx.WXK_DOWN, owner=frame)
                menu_session['phase'] = 'home'
                await_menu(epoch, 'home', lambda: receipt['highlighted'] == path[0], lambda: advance(0))
                press(wx.WXK_HOME, owner=frame)

            def open_by_key(_):
                # Arm observations before a key can enter a native menu/modal
                # loop, just as the Return-to-dialog continuation above does.
                await_menu(epoch, 'opening', lambda: receipt['opened'], opened)
                press(ord('A'), wx.MOD_ALT, owner=frame)
            wait_for(lambda: ready() and owned_foreground(frame), open_by_key, 'owned frame before menu entry')

        def question_dialog(value):
            check('native question and task accessible names', value.question.GetName() == labels['question']
                  and value.mode.GetName() == labels['task'])
            check('native question receives keyboard focus', wx.Window.FindFocus() is value.question)
            if not state['escaped']:
                def escaped(_):
                    check('native Escape closes the question without a model or notebook change',
                        calls == [] and app.evidence(workspace, topic) == (original,))
                    state['escaped'] = True
                    invoke()
                wait_for(lambda: absent(value) and ready(), escaped, 'question closed by native Escape')
                press(wx.WXK_ESCAPE, owner=value)
                return
            question = QUESTION
            check('native clipboard is available for exact synthetic Unicode input', wx.TheClipboard.Open())
            try:
                check('native clipboard receives the exact synthetic question',
                    wx.TheClipboard.SetData(wx.TextDataObject(question)))
            finally:
                wx.TheClipboard.Close()
            press(ord('A'), wx.MOD_CONTROL, owner=value)
            press(ord('V'), wx.MOD_CONTROL, owner=value)
            def entered(_):
                observe_control('question-' + state['phase'], value.question, labels['question'], value=question)
                def choose():
                    press(wx.WXK_HOME, owner=value)
                    def chosen(_):
                        observe_control('task-' + state['phase'], value.mode, labels['task'], role='choice')
                        wait_for(lambda: dialog(labels['profile']), profile_dialog, 'profile selection')
                        click(value.FindWindow(wx.ID_OK))
                    wait_for(lambda: value.mode.GetSelection() == 0, chosen, 'native answer task choice')
                tab_to(value.mode, choose)
            wait_for(lambda: value.question.GetValue() == question, entered, 'exact keyboard question input')

        def profile_dialog(value):
            check('native local profile accessible name', value.GetName() == labels['profile'])
            choices, pending, visited = [], list(value.GetChildren()), 0
            while pending:
                child = pending.pop()
                visited += 1
                if visited > 64:
                    raise AssertionError('The native local profile picker exceeds its control budget.')
                if isinstance(child, wx.ListBox):
                    choices.append(child)
                pending.extend(child.GetChildren())
            check('native profile picker exposes one concrete model list', len(choices) == 1)
            def choose():
                press(wx.WXK_HOME, owner=value)
                def chosen(_):
                    wait_for(lambda: dialog(labels['consent'], 'text'), consent_dialog, 'exact consent')
                    click(value.FindWindow(wx.ID_OK))
                wait_for(lambda: value.GetSelection() == 0, chosen, 'native local model selection')
            tab_to(choices[0], choose)

        def consent_dialog(value):
            check('exact consent is native readonly text', value.text.GetName() == labels['request']
                  and not value.text.IsEditable() and wx.Window.FindFocus() is value.text)
            check('consent includes exact source but excludes notes', raw in value.text.GetValue()
                  and original.note not in value.text.GetValue())
            first_bytes(output / ('consent-' + state['phase'] + '.txt'),
                        value.text.GetValue().encode('utf-8'), MAX_REQUEST)
            observe_control('consent-' + state['phase'], value.text, labels['request'],
                value=value.text.GetValue(), readonly=True)
            if state['phase'] == 'consent-cancel':
                def cancelled(_):
                    check('consent Cancel sent no request', calls == [] and app.evidence(workspace, topic) == (original,))
                    state['phase'] = 'save'
                    invoke()
                wait_for(lambda: absent(value) and ready(), cancelled, 'idle after consent Cancel')
                click(value.FindWindow(wx.ID_CANCEL))
            elif state['phase'] == 'save':
                wait_for(lambda: dialog(labels['title'], 'text'), result_dialog,
                         'first actual generated draft review', seconds=620)
                click(value.accept)
            else:
                wait_for(lambda: recorder.second_sent.is_set() and frame.working,
                         stop_request, 'second actual HTTP request sent', seconds=30)
                click(value.accept)

        def result_dialog(value):
            first_bytes(output / 'first-rendered-review.txt', value.text.GetValue().encode('utf-8'),
                        MAX_RESPONSE)
            check('generated draft has native accessible name and readonly focus',
                value.text.GetName() == labels['result'] and not value.text.IsEditable()
                and wx.Window.FindFocus() is value.text)
            check('generated judgment and authentic originals remain distinct',
                labels['generated'] in value.text.GetValue()
                and json.dumps(raw, ensure_ascii=False) in value.text.GetValue()
                and original.anchor.identity.revision in value.text.GetValue())
            check('preview has not changed existing notebook', app.evidence(workspace, topic) == (original,))
            observe_control('generated draft', value.text, labels['result'],
                value=value.text.GetValue(), readonly=True)
            click(value.accept)
            wait_for(lambda: ready() and len(app.evidence(workspace, topic)) == 2,
                     saved, 'ordinary notebook save')

        def saved(_):
            rows = app.evidence(workspace, topic)
            check('new saved draft preserves original note and exact source',
                  original in rows and len(calls) == 1 and any(labels['generated'] in r.note for r in rows))
            check('saved note reopens without another model request',
                  LibraryApp(app.root).evidence(workspace, topic) == rows and len(calls) == 1)
            first_json(output / 'save-and-reopen.json', {
                'saved_note_count': len(rows), 'original_note_preserved': original in rows,
                'reopened_rows_equal': LibraryApp(app.root).evidence(workspace, topic) == rows,
                'model_posts_before_reopen': len(calls), 'model_posts_after_reopen': len(calls),
                'notes': [row.note for row in rows]})
            state['phase'] = 'stop'
            invoke()

        def stop_request(_):
            check('second actual request was sent before native Stop',
                  recorder.second_sent.is_set() and len(calls) == 2 and calls[1]['sent'])
            check('the first Stop attempt still has an active original request',
                  not recorder.second_finished.is_set())
            state['stop_click_started'] = monotonic()
            check('existing native Stop control is enabled', frame.cancel_button.IsEnabled())
            click(frame.cancel_button)
            wait_for(lambda: ready() and recorder.second_finished.is_set(), stopped,
                     'ordinary transport settlement after native Stop', seconds=STOP_SECONDS)

        def stopped(_):
            first_json(output / 'first-stop-outcome.json', {
                'call': calls[1], 'stop_click_started': state['stop_click_started'],
                'settled_at': monotonic(), 'saved_note_count': len(app.evidence(workspace, topic)),
                'retry': False})
            check('the first actual Stop cancelled the ordinary request',
                  stop_confirmed(calls[1], state['stop_click_started']))
            state['stopped'] = True
            check('Stop publishes no additional draft and performs no retry',
                  len(app.evidence(workspace, topic)) == 2 and len(calls) == 2)
            check('all original bytes remain unchanged', assets ==
                  {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.iterdir()})
            check('ordinary frame restores scope and current operation controls',
                  ready() and frame.choice.IsEnabled() and not frame.cancel_button.IsEnabled())
            check('completed Stop restores readable native status focus',
                owned_foreground(frame) and wx.Window.FindFocus() is frame.status)
            def restored_focus():
                observe_control('restored library scope', frame.choice, labels['scope'], role='choice')
                check('every keyboard button activation reached its native handler',
                    all(row['observed'] for row in button_events))
                check('every native menu attempt opened and selected its exact command',
                    all(row['opened'] and row['closed'] and row['selected'] == row['target']
                        for row in native_menus))
                state['complete'] = True
                frame.Close()
            tab_to(frame.choice, restored_focus, reverse=True)

        def open_topic(_):
            frame._open_workspace(workspace, topic)
            wait_for(lambda: ready() and frame.evidence is not None
                and frame.evidence.displayed is not None
                and frame.evidence.displayed.evidence_id == evidence,
                lambda _: invoke(), 'active saved evidence topic')

        started = monotonic()
        deadline = started + GUI_SECONDS
        timeout = wx.CallLater(GUI_SECONDS * 1000,
            lambda: fail('Native research route exceeded its finite GUI allowance.'))
        wait_for(ready, open_topic, 'initial desktop')
        try:
            gui.MainLoop()
        finally:
            timeout.Stop()
            for timer in timers:
                timer.Stop()
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            if frame:
                if menu_cleanup:
                    try:
                        final_menu = menu_observer.thread_state(int(frame.GetHandle()))
                        menu_cleanup.append(dict(final=final_menu,
                            status='CLOSED' if not final_menu['in_menu'] else 'STILL_ACTIVE'))
                        if final_menu['in_menu']:
                            failures.append('The owned native menu remained active after failure cleanup.')
                    except Exception as exc:
                        failures.append('Final owned native menu observation: ' + str(exc))
                frame.Destroy()
                gui.ProcessPendingEvents()
    if len(calls) == 2 and not (output / 'first-stop-outcome.json').exists():
        first_json(output / 'first-stop-outcome.json', {
            'call': calls[1], 'stop_click_started': state.get('stop_click_started'),
            'phase_reached': state['phase'], 'settled_at': monotonic(),
            'outcome': ('ORIGINAL_RESPONSE_COMPLETED_BEFORE_CONFIRMED_STOP'
                        if calls[1]['status'] == 'RETURNED_ORIGINAL_BYTES'
                        else 'STOP_NOT_CONFIRMED_BY_COMPLETE_NATIVE_ROUTE'),
            'retry': False})
    if not failures and not state['complete']:
        failures.append('The native route did not finish all phases.')
    report = dict(status='FAIL' if failures else 'PASS', language=args.language,
        platform=platform.system(), wx_version=wx.version(), checks=checks, errors=failures,
        native_keyboard='wx.UIActionSimulator; exact owned foreground only',
        keyboard_events=keyboard_events, button_key_activations=button_events,
        native_menus=native_menus, native_providers=native_providers,
        wx_menu_events=wx_menu_events, native_menu_cleanup=menu_cleanup,
        native_scenario_seconds=monotonic() - started,
        probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        provider_observer_sha256=sha256(Path(sys.modules[observe.__module__].__file__).read_bytes()).hexdigest(),
        provider_validator_sha256=sha256(Path(sys.modules[validate_rows.__module__].__file__).read_bytes()).hexdigest(),
        model_transport='ORDINARY_DIRECTTRANSPORT_LOOPBACK',
        actual_model='FIRST_ORIGINAL_POSTS_RETAINED' if calls else 'NOT_CALLED',
        model_post_count=len(calls), maximum_model_posts=MAX_POSTS,
        first_stop_outcome_retried=False, semantic_quality='NOT_ASSESSED',
        fresh_quality_credit=False, application_installed=False, installer='NOT_RUN',
        observer_violations=recorder.violations,
        windows_native='PASS' if not failures and sys.platform == 'win32' else 'NOT_RUN',
        physical_keyboard='NOT_RUN', nvda='NOT_RUN', source_sha256={
            m.__name__: sha256(Path(m.__file__).read_bytes()).hexdigest()
            for m in (local_answers, research_answers, desktop_app)})
    first_json(args.report, report)
    first_json(output / 'original-call-summary.json', {'calls': calls,
        'approvals': recorder.approvals, 'violations': recorder.violations})
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return report



def validate_preflight(path, expected, native_directory):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 65536,
            'The required zero-model preflight is absent or oversized.')
    raw = path.read_bytes()
    value = decode(raw)
    require(value.get('schema') == 'carr-native-research-model-preflight/1'
            and value.get('status') == 'PASS'
            and value.get('source') == source_identity(expected)
            and value.get('native_prerequisites') == native_prerequisites(native_directory)
            and value.get('model_calls') == 0,
            'The first zero-model prerequisites do not bind this exact source.')
    return {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}


def worker(args):
    before = source_identity(args.expected_source)
    prior = validate_preflight(args.preflight, args.expected_source, args.native_prerequisites)
    controller = load_controller()
    recorder = None
    result = {'schema': 'carr-native-research-model-execution/1', 'action': args.action,
        'status': 'FAIL', 'source_before': before, 'preflight': prior,
        'maximum_model_posts': MAX_POSTS, 'semantic_quality': 'NOT_ASSESSED',
        'fresh_quality_credit': False, 'installer': 'NOT_RUN', 'application_installed': False,
        'physical_keyboard': 'NOT_RUN', 'human_nvda': 'NOT_RUN', 'automatic_retry': False}
    try:
        if args.action == 'acquire':
            prepared = controller.prepare(args.runtime_root)
            result.update(status='PASS', preparation=prepared, model_calls=0)
        else:
            require(args.action == 'prove', 'Unknown finite proof action.')
            # Imported only in the supervised Windows worker, after zero-model
            # prerequisites. The existing policy admits numeric loopback only.
            sys.path.insert(0, str(ROOT / 'tests/ui'))
            from scripts.ci_check import NETWORK_POLICY
            saved_argv = sys.argv
            try:
                sys.argv = [sys.argv[0], 'numeric-loopback']
                exec(NETWORK_POLICY, {})
            finally:
                sys.argv = saved_argv
            recorder = OriginalCalls(args.output)
            with recorder.observing(), OrdinaryServer(controller,
                    args.runtime_root / controller.MANIFEST, args.output) as server:
                server.await_ready()
                native = run_native_route(args.output, recorder)
            require(native['status'] == 'PASS' and not recorder.violations
                    and len(recorder.calls) == MAX_POSTS
                    and all(row['sent'] for row in recorder.calls)
                    and recorder.calls[0]['status'] == 'RETURNED_ORIGINAL_BYTES'
                    and recorder.calls[1]['status'] == 'ERROR'
                    and recorder.calls[1].get('error') == CANCEL_REASON
                    and recorder.calls[1].get('cancelled_observed') is True,
                    'The first ordinary completion and Stop proof did not both pass.')
            result.update(status='PASS', model_posts=MAX_POSTS,
                native_report_sha256=sha256((args.output / 'native-route.json').read_bytes()).hexdigest(),
                ordinary_controller_cleanup='CONFIRMED')
    except BaseException as error:
        result.update(error_type=type(error).__name__, error=str(error),
                      traceback=traceback.format_exc())
    finally:
        if recorder is not None:
            result.update(original_calls=recorder.calls, original_approvals=recorder.approvals,
                observer_violations=recorder.violations,
                model_posts_sent=sum(row.get('sent') is True for row in recorder.calls))
            if recorder.violations:
                result['status'] = 'FAIL'
        try:
            after = source_identity(args.expected_source)
            result['source_after'] = after
            require(after == before, 'The source changed during the first proof.')
        except BaseException as error:
            result.update(status='FAIL', source_after_error_type=type(error).__name__)
        first_json(args.output / 'execution.json', result)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['status'] == 'PASS' else 2


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preflight', 'acquire', 'prove'))
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--native-prerequisites', type=Path, required=True)
    parser.add_argument('--preflight', type=Path)
    parser.add_argument('--runtime-root', type=Path)
    parser.add_argument('--worker', action='store_true', help='Internal supervised child mode.')
    args = parser.parse_args(argv)
    require(os.environ.get('GITHUB_RUN_ATTEMPT') == '1',
            'Only the original first workflow attempt is admitted.')
    require(sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 18),
            'This proof requires Windows x64 CPython3.11.18.')
    args.output = args.output.absolute()
    args.native_prerequisites = args.native_prerequisites.absolute()
    if args.runtime_root is not None:
        args.runtime_root = args.runtime_root.absolute()
    if args.preflight is not None:
        args.preflight = args.preflight.absolute()
    if args.worker:
        require(args.action != 'preflight' and args.output.is_dir()
                and args.preflight is not None and args.runtime_root is not None,
                'The supervised worker is missing its fixed proof inputs.')
        return worker(args)
    args.output.mkdir(parents=True, exist_ok=False)
    before = source_identity(args.expected_source)
    if args.action == 'preflight':
        require(args.preflight is None and args.runtime_root is None,
                'Zero-model preflight does not accept a runtime target.')
        proof = {'schema': 'carr-native-research-model-preflight/1', 'status': 'PASS',
            'source': before, 'native_prerequisites': native_prerequisites(args.native_prerequisites),
            'legacy_modules': legacy_module_preflight(args.output), 'model_calls': 0}
        first_json(args.output / 'preflight.json', proof, 65536)
        print(json.dumps(proof, ensure_ascii=False), flush=True)
        return 0
    require(args.preflight is not None and args.runtime_root is not None,
            'Execution requires the exact prior zero-model proof and explicit external runtime.')
    validate_preflight(args.preflight, args.expected_source, args.native_prerequisites)
    from scripts.ci_check import _run_test_process
    maximum = ACQUISITION_SECONDS if args.action == 'acquire' else PROOF_SECONDS
    command = [sys.executable, '-B', str(Path(__file__).resolve()), args.action, '--worker',
        '--expected-source', args.expected_source, '--output', str(args.output),
        '--native-prerequisites', str(args.native_prerequisites),
        '--preflight', str(args.preflight), '--runtime-root', str(args.runtime_root)]
    receipt = {'schema': 'carr-native-research-owned-process/1', 'status': 'FAIL',
        'action': args.action, 'hard_seconds': maximum, 'automatic_retry': False,
        'source': before, 'cleanup_owner': 'scripts.ci_check._run_test_process'}
    started = monotonic()
    try:
        code = _run_test_process(command, env=dict(os.environ), cwd=ROOT, timeout=maximum)
        receipt.update(status='PASS' if code == 0 else 'FAIL', original_exit_code=code,
                       owned_family_cleanup='CONFIRMED_BY_REQUIRED_PROCESS_OWNER')
    except BaseException as error:
        receipt.update(error_type=type(error).__name__, error=str(error),
                       original_exit_code=None)
    finally:
        if args.action == 'prove':
            try:
                receipt['native_firewall_cleanup'] = NativeFirewall.recover(args.output)
            except BaseException as error:
                receipt.update(status='FAIL', native_firewall_cleanup={
                    'status': 'UNCONFIRMED', 'error_type': type(error).__name__, 'error': str(error)})
        receipt['elapsed_seconds'] = monotonic() - started
        first_json(args.output / 'process.json', receipt)
    return 0 if receipt['status'] == 'PASS' else 2


if __name__ == '__main__':
    raise SystemExit(main())
