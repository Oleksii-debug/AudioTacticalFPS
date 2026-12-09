"""Run the reviewed private Windows join locally, with unchanged acceptance gates.

Default: read-only admission and plan. --execute runs a finite, hash-pinned
recipe from an existing private checkout. No private source is included here,
and neither credentials nor observations are uploaded by this runner.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import time
import uuid

PRIVATE_COMMIT = '6c2fe87eb6c945ece677128442edbbd7a42cafec'
PUBLIC_COMMIT = '3645baee3fbabafb999fa7cdd1afef1789173748'
CORE_MANIFEST = '20e7dac20991460fef5ac52c173ca0896c3bc48fee107b3551c91c588c0e21dc'
WORKFLOW = '.github/workflows/res01-res07-installed-join.yml'
WORKFLOW_SHA256 = '24cbf52dd7d234b6975648ef6a0606fb42c9156a0d5e02cd891a77e7be3b0cb2'
CHECKOUTS = {
    'product': (PUBLIC_COMMIT, ('carr-library',)),
    'acquisition': ('c0bfd771de73bd113e899069323fc66914475e09', ('carr-library',)),
    'private-qualification': (PRIVATE_COMMIT, ('qualification', WORKFLOW)),
    'private-handoff': ('00010261552b7868d61de503fd56a00a26b69d3b', (
        'handoff/resonance/source/voice-tools/перенести_голос.py',
        'handoff/resonance/source/multilingual-core/Runtime/converted_voices.py',
        'handoff/resonance/source/multilingual-core/Runtime/english_phonetics.py',
        'handoff/resonance/source/multilingual-core/Runtime/reference_voices.py',
        'handoff/resonance/source/multilingual-core/Runtime/session_control.py',
        'handoff/resonance/source/multilingual-core/Runtime/speech_text.py',
        'handoff/resonance/source/multilingual-core/Runtime/voice_catalog.py',
        'handoff/resonance/source/multilingual-core/Runtime/voice_delivery.py')),
}


@dataclass(frozen=True)
class Stage:
    key: str
    name: str
    seconds: int
    directory: str = '.'
    environment: tuple[str, ...] = ()


STAGES = (
    Stage('admission', 'Refuse unbound or unsuccessful public CORE before asset acquisition', 180,
          environment=('PRIVATE_JOIN_ROOT', 'PRIVATE_JOIN_EVIDENCE', 'PRIVATE_JOIN_COMPONENTS')),
    Stage('source-contracts', 'Require all retained 68 cases and nine recipient-package contracts', 600),
    Stage('build-core', 'Rebuild the exact transferable public CORE recipe', 5400, 'product/carr-library',
          ('CARR_NATIVE_SETUP_WORK', 'PRIVATE_JOIN_CORE')),
    Stage('core-equality', 'Require byte-identical qualified public manifest before installation', 600),
    Stage('install-core', 'Execute the unchanged sealed offline installer and admit the actual installed prefix', 1200),
    Stage('release-build-scratch', "Release only this run's completed CORE acquisition scratch", 300),
    Stage('prepare-openvoice', 'Package, extract and execute the actual owner OpenVoice user entry', 1800),
    Stage('qualify-openvoice', 'Qualify all seven actual installed OpenVoice phases with active program outbound blocks', 1200),
    Stage('asr-tools', 'Install existing ASR acquisition tools into the separate host only', 600),
    Stage('prepare-asr', 'Admit the already-qualified original-worker companion on the separate acquisition host', 2700),
    Stage('qualify-asr', 'Qualify actual installed supplied-worker registration, exports, stop and independent restore', 1800),
    Stage('join', 'Join real component evidence and reverify the same installed CORE', 600),
)
CAPTURE = Stage('capture', 'Retain bounded original private observations in the primary log', 180)
OMITTED = (
    'Preserve the reviewed source bytes',
    'Retain the actual qualified owner bootstrap privately',
    'Keep an optional duplicate of the already logged private JSON observations',
)
ENVIRONMENT_NAMES = frozenset(name for stage in STAGES for name in stage.environment)
MAX_SOURCE_FILE = 256 * 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def ordinary(path, *, directory=False):
    path = Path(os.path.abspath(path))
    for candidate in (path, *path.parents):
        info = candidate.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'Linked/reparse paths are not accepted: ' + str(candidate))
    info = path.stat()
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
            'An ordinary local path is required: ' + str(path))
    return path


def snapshot(path):
    path = ordinary(path)
    before = path.stat()
    require(before.st_nlink == 1 and before.st_size <= MAX_SOURCE_FILE,
            'A source file is shared or exceeds the size limit: ' + str(path))
    git_hash = hashlib.sha1(b'blob ' + str(before.st_size).encode('ascii') + b'\0')
    sha256 = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            git_hash.update(block)
            sha256.update(block)
    after = path.stat()
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            'A source file changed while being checked.')
    return {'blob': git_hash.hexdigest(), 'sha256': sha256.hexdigest(), 'bytes': before.st_size}


def git_environment():
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(('GIT_', 'GH_', 'GITHUB_'))}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0',
               GIT_ALLOW_PROTOCOL='', GIT_OPTIONAL_LOCKS='0', GIT_CONFIG_COUNT='2',
               GIT_CONFIG_KEY_0='core.fsmonitor', GIT_CONFIG_VALUE_0='false',
               GIT_CONFIG_KEY_1='core.hooksPath', GIT_CONFIG_VALUE_1=os.devnull)
    return env


def git(root, executable, *arguments):
    result = subprocess.run([str(executable), '-C', str(root), *arguments],
                            env=git_environment(), capture_output=True, timeout=60, check=False)
    require(result.returncode == 0, 'Cannot read the required local Git source identity.')
    require(len(result.stdout) <= 16 * 1024**2, 'The source inventory exceeds its byte limit.')
    return result.stdout


def admit_checkout(root, executable, commit, scopes):
    root = ordinary(root, directory=True)
    require(git(root, executable, 'rev-parse', 'HEAD').decode('ascii').strip() == commit,
            'Checkout HEAD differs from its fixed qualification commit: ' + root.name)
    records = git(root, executable, 'ls-tree', '-r', '-z', commit, '--', *scopes)
    inventory = {}
    for record in records.split(b'\0'):
        if not record:
            continue
        metadata, raw_name = record.split(b'\t', 1)
        mode, kind, expected = metadata.decode('ascii').split()
        name = raw_name.decode('utf-8')
        relative = Path(name)
        require(mode in ('100644', '100755') and kind == 'blob'
                and not relative.is_absolute() and '..' not in relative.parts,
                'The qualified source contains an unsupported entry.')
        observed = snapshot(root / relative)
        require(observed['blob'] == expected, 'Source bytes differ from Git: ' + root.name + '/' + name)
        inventory[name] = observed
    require(bool(inventory), 'The required source inventory is empty.')
    # Imports and wheel building must not find untracked code beside the pinned
    # files. Reject ignored files too; Git status alone does not establish this.
    actual = set()
    for scope in scopes:
        selected = root / scope
        if selected.is_file():
            actual.add(selected.relative_to(root).as_posix())
            continue
        ordinary(selected, directory=True)
        for directory, folders, files in os.walk(selected, followlinks=False):
            for name in folders:
                ordinary(Path(directory) / name, directory=True)
            for name in files:
                item = ordinary(Path(directory) / name)
                actual.add(item.relative_to(root).as_posix())
    require(actual == set(inventory), 'Use a fresh checkout without generated or extra source files: ' + root.name)
    return inventory


def extract_recipe(raw):
    require(len(raw) < 128 * 1024 and hashlib.sha256(raw).hexdigest() == WORKFLOW_SHA256,
            'The private workflow is not the reviewed exact recipe.')
    text = raw.decode('utf-8')
    require(text.count('\n    steps:\n') == 1, 'Expected exactly one reviewed job step list.')
    steps = text.split('\n    steps:\n', 1)[1]
    blocks = re.split(r'^      - ', steps, flags=re.MULTILINE)[1:]
    named = {}
    for block in blocks:
        if block.startswith('uses: '):
            continue  # Local, already admitted checkouts and interpreter replace Actions setup.
        require(block.startswith('name: '), 'An unexpected workflow step cannot execute locally.')
        name = block.split('\n', 1)[0][6:]
        require(name not in named, 'Duplicate qualification step.')
        named[name] = block
    expected_names = {stage.name for stage in (*STAGES, CAPTURE)} | set(OMITTED)
    require(set(named) == expected_names, 'The finite qualification step inventory changed.')
    scripts = {}
    for stage in (*STAGES, CAPTURE):
        block = named[stage.name]
        require(block.count('\n        run: |\n') == 1, 'Expected one literal PowerShell body.')
        header, body = block.split('\n        run: |\n', 1)
        directory = re.findall(r'^        working-directory: (.+)$', header, re.MULTILINE)
        require(directory == ([stage.directory] if stage.directory != '.' else []),
                'The pinned stage working directory changed.')
        lines = body.rstrip('\n').split('\n')
        require(all(not line or line.startswith('          ') for line in lines),
                'Unexpected content after the PowerShell body.')
        script = '\n'.join(line[10:] if line else '' for line in lines) + '\n'
        require('${{' not in script, 'Actions expressions cannot run outside their reviewed context.')
        scripts[stage.key] = script
    return scripts


def plan(workspace, output, git_executable):
    workspace = ordinary(workspace, directory=True)
    output = Path(os.path.abspath(output))
    ordinary(output.parent, directory=True)
    require(not output.exists() and not output.is_symlink(), 'Preserve the existing output; choose a fresh directory.')
    require(not output.is_relative_to(workspace) and not workspace.is_relative_to(output),
            'The output must be separate from the source checkouts.')
    inventories = {name: admit_checkout(workspace / name, git_executable, *selection)
                   for name, selection in CHECKOUTS.items()}
    workflow = workspace / 'private-qualification' / WORKFLOW
    scripts = extract_recipe(workflow.read_bytes())
    receipt = {'schema': 'resonance-local-private-qualification/1', 'status': 'PLANNED_NOT_RUN',
               'execution_origin': 'local_windows', 'private_commit': PRIVATE_COMMIT,
               'source_commit': PUBLIC_COMMIT, 'core_manifest_sha256': CORE_MANIFEST,
               'workflow_sha256': WORKFLOW_SHA256, 'source_files': sum(map(len, inventories.values())),
               'workspace': str(workspace), 'output': str(output),
               'steps': [{'id': stage.key, 'name': stage.name,
                          'source_body_sha256': hashlib.sha256(scripts[stage.key].encode()).hexdigest()}
                         for stage in STAGES],
               'actual_source_contracts': 'NOT_RUN', 'actual_installed_join': 'NOT_RUN',
               'network': 'ONLY_ON_EXPLICIT_EXECUTE', 'remote_writes': 'NONE',
               'credential': 'EXISTING_GITHUB_TOKEN_ONLY_FOR_PRIVATE_INPUT_ACQUISITION'}
    return receipt, inventories, scripts


def recheck_sources(workspace, inventories):
    for checkout, inventory in inventories.items():
        for name, expected in inventory.items():
            require(snapshot(workspace / checkout / name) == expected,
                    'Qualified source changed after admission: ' + checkout + '/' + name)


def write_record(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf-8')
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def actions_powershell_script(body):
    # Match actions/runner ScriptHandlerHelpers.FixUpScriptContents for pwsh.
    # A missing command must be a terminating failure, and a final native
    # nonzero status must not become a successful -File process exit.
    return ("$ErrorActionPreference = 'stop'\n" + body
            + "\nif ((Test-Path -LiteralPath variable:\\LASTEXITCODE)) { exit $LASTEXITCODE }\n")


def read_stage_environment(path, stage, output):
    raw = ordinary(path).read_bytes()
    require(len(raw) <= 32768, 'The stage environment record is too large.')
    updates = {}
    for line in raw.decode('utf-8-sig').splitlines():
        require('=' in line, 'Unsupported stage environment entry.')
        name, value = line.split('=', 1)
        require(name in stage.environment and name not in updates and value and '\x00' not in value,
                'The stage tried to replace an unapproved environment value.')
        target = Path(value)
        require(target.is_absolute() and '..' not in target.parts
                and target.is_relative_to(output / 'temp'),
                'A stage output escaped the owned temporary directory.')
        ordinary(target, directory=True)
        updates[name] = value
    require(set(updates) == set(stage.environment), 'The stage did not establish its required outputs.')
    return updates


def child_environment(workspace, output, git_executable, powershell, run_id):
    # Do not inherit credentials, Python startup hooks, pip sources, proxies or
    # unrelated GitHub context into build/test/model subprocesses.
    names = ('SYSTEMROOT', 'WINDIR', 'COMSPEC', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA',
             'PROGRAMDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)', 'COMMONPROGRAMFILES',
             'COMMONPROGRAMFILES(X86)', 'PUBLIC', 'SYSTEMDRIVE', 'HOMEDRIVE', 'HOMEPATH',
             'PROCESSOR_ARCHITECTURE', 'PROCESSOR_IDENTIFIER', 'NUMBER_OF_PROCESSORS', 'PATHEXT')
    env = {key: value for key, value in os.environ.items() if key.upper() in names}
    system = Path(env.get('SYSTEMROOT', env.get('SystemRoot', r'C:\Windows')))
    env.update(PATH=os.pathsep.join(map(str, (output / 'host/Scripts', git_executable.parent,
                    powershell.parent, system / 'System32', system,
                    system / 'System32/WindowsPowerShell/v1.0'))),
               TEMP=str(output / 'temp'), TMP=str(output / 'temp'),
               RUNNER_TEMP=str(output / 'temp'), GITHUB_WORKSPACE=str(workspace),
               GITHUB_SHA=PRIVATE_COMMIT, GITHUB_RUN_ID=run_id, GITHUB_RUN_ATTEMPT='1',
               GITHUB_REPOSITORY='Oleksii-debug/kx-47', SOURCE_DATE_EPOCH='315532800',
               PYTHONUTF8='1', PYTHONUNBUFFERED='1', PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1',
               PIP_DISABLE_PIP_VERSION_CHECK='1', PIP_CONFIG_FILE=os.devnull,
               DO_NOT_TRACK='1', HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
               HF_HUB_DISABLE_IMPLICIT_TOKEN='1', ORT_DISABLE_TELEMETRY='1',
               OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', SSLKEYLOGFILE='')
    env.update({key: value for key, value in git_environment().items() if key.startswith('GIT_')})
    return env


def load_process_owner(workspace):
    require(not any(name == 'carr_library' or name.startswith('carr_library.') for name in sys.modules),
            'Start this runner with an isolated Python process (-I -B).')
    source = workspace / 'product/carr-library'
    sys.path.insert(0, str(source / 'src'))
    try:
        spec = importlib.util.spec_from_file_location('_resonance_local_join_process_owner',
                    source / 'scripts/windows_standard_installer_smoke.py')
        owner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(owner)
    finally:
        sys.path.pop(0)
    return owner


def owned_command(owner, command, *, directory, env, log, timeout):
    with log.open('xb') as stream:
        try:
            child = owner.JobProcess([str(value) for value in command], cwd=directory,
                                     env=env, stdin_pipe=False, stdout=stream, stderr=stream)
        except owner.AudioCleanupPending as error:
            owner.wait_cleanup_owner(error.cleanup_owner)
            raise
        try:
            deadline = time.monotonic() + timeout
            code = child.wait(timeout=timeout)
            owner.wait_owned_tree(child, deadline=deadline)
        finally:
            owner.stop_owned_process(child)
    return code


def firewall_cleanup_script(run_id):
    require(re.fullmatch(r'local-[0-9a-f]{32}', run_id) is not None, 'Invalid local run identity.')
    names = [f'private-join-{kind}-{run_id}-1-{index}'
             for kind, count in (('install', 2), ('openvoice', 6), ('asr', 4)) for index in range(count)]
    return ("$ErrorActionPreference = 'Stop'\n$names = @(\n"
            + ',\n'.join("'" + name + "'" for name in names) + "\n)\n"
            + "$stored = @(Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction Stop)\n"
            + "foreach ($rule in $stored) {\n"
            + "  if ($names -ccontains $rule.Name) { $rule | Remove-NetFirewallRule -ErrorAction Stop }\n"
            + "}\n"
            + "$remainingStored = @(Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction Stop | Where-Object { $names -ccontains $_.Name })\n"
            + "$remainingActive = @(Get-NetFirewallRule -PolicyStore ActiveStore -ErrorAction Stop | Where-Object { $names -ccontains $_.Name })\n"
            + "if ($remainingStored.Count -ne 0 -or $remainingActive.Count -ne 0) { throw 'Owned firewall rule cleanup is incomplete.' }\n")


def execute(workspace, output, git_executable, powershell, receipt, inventories, scripts):
    require(sys.platform == 'win32' and sys.version_info[:2] == (3, 11) and struct.calcsize('P') == 8,
            'Execute requires Windows x64 and CPython 3.11. Planning is portable.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Invoke the runner with -I -B.')
    import ctypes
    require(bool(ctypes.windll.shell32.IsUserAnAdmin()),
            'Run the qualification from an elevated Windows terminal; its exact program firewall rules require administrator rights.')
    token = os.environ.get('GITHUB_TOKEN')
    require(type(token) is str and bool(token.strip()),
            'The existing GITHUB_TOKEN environment variable must permit reading the private companion assets.')
    recheck_sources(workspace, inventories)
    owner = load_process_owner(workspace)
    output.mkdir(exist_ok=False)
    for name in ('temp', 'scripts', 'logs', 'environment'):
        (output / name).mkdir()
    run_id = 'local-' + uuid.uuid4().hex
    write_record(output / 'intent.json', dict(receipt, local_run_id=run_id))
    env = child_environment(workspace, output, git_executable, powershell, run_id)
    result = dict(receipt, status='RUNNING', local_run_id=run_id, steps=[],
                  firewall_cleanup='NOT_RUN', observation_capture='NOT_RUN')
    failure = None
    deadline = time.monotonic() + 180 * 60  # Same complete-job budget as the private recipe.

    def stage_run(stage):
        script = output / 'scripts' / (stage.key + '.ps1')
        script.write_text(actions_powershell_script(scripts[stage.key]), encoding='utf-8-sig', newline='')
        environment = output / 'environment' / (stage.key + '.txt')
        environment.touch(exist_ok=False)
        selected = dict(env, GITHUB_ENV=str(environment))
        if stage.key == 'prepare-asr':
            selected['GITHUB_TOKEN'] = token
        print('Running / Виконується: ' + stage.name, flush=True)
        started = time.monotonic()
        budget = stage.seconds if stage == CAPTURE else min(stage.seconds, deadline - time.monotonic())
        require(budget > 0, 'The complete private qualification exceeded its 180-minute budget.')
        code = owned_command(owner, [powershell, '-NoLogo', '-NoProfile', '-NonInteractive', '-File', script],
                             directory=workspace / stage.directory, env=selected,
                             log=output / 'logs' / (stage.key + '.log'), timeout=budget)
        result['steps'].append({'id': stage.key, 'exit_code': code,
                                'elapsed_seconds': round(time.monotonic() - started, 3),
                                'source_body_sha256': hashlib.sha256(scripts[stage.key].encode()).hexdigest(),
                                'executed_script_sha256': hashlib.sha256(script.read_bytes()).hexdigest()})
        require(code == 0, 'Qualification stopped at ' + stage.key + '; see its retained local log.')
        env.update(read_stage_environment(environment, stage, output))

    try:
        version_file = output / 'powershell-version.txt'
        version_probe = output / 'scripts/check-powershell.ps1'
        version_probe.write_text("$ErrorActionPreference = 'Stop'\n"
            "if ($PSVersionTable.PSVersion.Major -ne 7) { throw 'PowerShell 7 is required.' }\n"
            "$PSVersionTable.PSVersion.ToString()\n", encoding='utf-8-sig', newline='')
        code = owned_command(owner, [powershell, '-NoLogo', '-NoProfile', '-NonInteractive', '-File', version_probe],
                             directory=output, env=env, log=version_file, timeout=30)
        require(code == 0, 'The reviewed qualification requires PowerShell 7 (pwsh.exe).')
        # A separate build host prevents pip from changing the caller's Python.
        code = owned_command(owner, [sys.executable, '-I', '-B', '-m', 'venv', '--copies', output / 'host'],
                             directory=output, env=env, log=output / 'logs/host-creation.log', timeout=180)
        require(code == 0, 'Cannot create the separate local build interpreter.')
        for stage in STAGES:
            recheck_sources(workspace, inventories)
            stage_run(stage)
        joined_path = ordinary(Path(env['PRIVATE_JOIN_EVIDENCE']) / 'joined-result.json')
        joined_raw = joined_path.read_bytes()
        require(len(joined_raw) <= 2 * 1024**2, 'The original final join exceeds its record budget.')
        joined = json.loads(joined_raw)
        require(joined.get('status') == 'PASS' and joined.get('private_commit') == PRIVATE_COMMIT
                and joined.get('source_commit') == PUBLIC_COMMIT
                and joined.get('core_manifest_sha256') == CORE_MANIFEST
                and len(joined.get('observations', {})) == 15,
                'The original finalizer did not produce the bound fifteen-observation join.')
        result.update(status='LOCAL_INSTALLED_JOIN_PASS', actual_source_contracts='77_PASS',
                      actual_installed_join='15_ORIGINAL_OBSERVATIONS_PASS',
                      joined_result=str(joined_path), joined_result_sha256=hashlib.sha256(joined_raw).hexdigest(),
                      core=env['PRIVATE_JOIN_CORE'], components=env['PRIVATE_JOIN_COMPONENTS'])
    except BaseException as error:
        failure = error
        result.update(status='INTERRUPTED' if isinstance(error, KeyboardInterrupt) else 'FAIL',
                      error_type=type(error).__name__)
    finally:
        # The source recipe normally removes its own rules. A killed shell can
        # miss its finally block; quiescent process ownership is established by
        # owned_command before this independent cleanup of exactly twelve names.
        cleanup = output / 'scripts/cleanup-owned-firewall.ps1'
        cleanup.write_text(firewall_cleanup_script(run_id), encoding='utf-8-sig', newline='')
        try:
            code = owned_command(owner, [powershell, '-NoLogo', '-NoProfile', '-NonInteractive', '-File', cleanup],
                                 directory=output, env=env, log=output / 'logs/cleanup-owned-firewall.log', timeout=120)
            require(code == 0, 'Owned firewall cleanup needs attention; retain this output directory.')
            result['firewall_cleanup'] = 'PASS'
        except BaseException as error:
            result.update(status='FAIL', firewall_cleanup='NOT_CONFIRMED')
            if failure is None:
                failure = error
        # Admission can write its first FAIL receipt before returning nonzero
        # and before GITHUB_ENV is admitted. The unchanged capture step derives
        # the evidence path from the run identity, so retain that partial result
        # too. A missing evidence tree remains an honest incomplete capture.
        try:
            stage_run(CAPTURE)
            result['observation_capture'] = 'PASS'
        except BaseException as error:
            result['observation_capture'] = 'INCOMPLETE'
            if failure is None:
                failure = error
                result['status'] = 'FAIL'
        write_record(output / 'local-run.json', result)
    if failure is not None:
        raise failure
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True, help='Fresh fixed checkouts in the documented directory layout.')
    parser.add_argument('--output', type=Path, required=True, help='New external local output directory; never reused or deleted.')
    parser.add_argument('--git', type=Path, default=shutil.which('git'))
    parser.add_argument('--powershell', type=Path, default=shutil.which('pwsh'), help='PowerShell 7 executable, required only with --execute.')
    parser.add_argument('--execute', action='store_true', help='Explicitly download reviewed inputs, install the disposable CORE, and run all native gates.')
    args = parser.parse_args(argv)
    try:
        require(args.git is not None, 'Git is required to verify the exact local source checkouts.')
        git_executable = ordinary(args.git)
        workspace, output = Path(os.path.abspath(args.workspace)), Path(os.path.abspath(args.output))
        receipt, inventories, scripts = plan(workspace, output, git_executable)
        if args.execute:
            require(args.powershell is not None, 'PowerShell 7 (pwsh.exe) is required for the reviewed Windows recipe.')
            receipt = execute(workspace, output, git_executable, ordinary(args.powershell), receipt, inventories, scripts)
        print(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    except KeyboardInterrupt:
        print('Зупинено; локальні докази збережені. Interrupted; local evidence is retained.', file=sys.stderr)
        return 130
    except Exception as error:
        # Never echo credential-bearing child stderr or arbitrary exception data.
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        token = os.environ.get('GITHUB_TOKEN')
        if token:
            message = message.replace(token, '[REDACTED]')
        print('Перевірку не завершено / Qualification not completed: ' + message, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
