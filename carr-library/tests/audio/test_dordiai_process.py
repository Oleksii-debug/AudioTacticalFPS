"""Real owned synthetic children; no supplied models or private voice assets."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest

from carr_library.audio.dordiai_process import OFFLINE_BOOTSTRAP, native_russian_policy
from carr_library.audio.engines import EngineUnavailable, _run
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError


C_SOURCE = r'''
#include <stdio.h>
#include <string.h>
int main(int argc, char **argv) {
    if (argc != 6 || strcmp(argv[1], "serve-pipe") ||
        strcmp(argv[2], "--config") || strcmp(argv[4], "--profiles")) return 3;
    FILE *config = fopen(argv[3], "rb");
    if (!config) return 4;
    fclose(config);
    puts("NATIVE_PIPE_FIXTURE_OK");
    return 0;
}
'''
CS_SOURCE = r'''
using System;
using System.IO;
using System.Runtime.InteropServices;
public class NativePipeFixture {
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)]
    private static extern uint GetFileAttributesW(string path);
    public static int Main(string[] args) {
        if (args.Length != 5 || args[0] != "serve-pipe" ||
            args[1] != "--config" || args[3] != "--profiles") return 3;
        uint file = GetFileAttributesW(args[2]), directory = GetFileAttributesW(args[4]);
        if (file == 0xffffffff || directory == 0xffffffff || (directory & 16) == 0) return 4;
        Console.WriteLine("NATIVE_PIPE_FIXTURE_OK");
        return 0;
    }
}
'''


@pytest.fixture
def native_installation(tmp_path):
    root = (tmp_path / 'runtime Україна').resolve()
    model = root / 'models/PocketTTS/ru'
    profiles = root / 'models/voices/native_profiles'
    model.mkdir(parents=True)
    profiles.mkdir(parents=True)
    executable = model / 'pocket-ru.exe'
    if os.name == 'nt':
        source = tmp_path / 'native-fixture.cs'
        source.write_text(CS_SOURCE, encoding='utf-8')
        script = tmp_path / 'compile-fixture.ps1'
        script.write_text(
            "param([string]$Source, [string]$Destination)\n"
            "$ErrorActionPreference = 'Stop'\n"
            "Add-Type -Path $Source -OutputAssembly $Destination -OutputType ConsoleApplication\n",
            encoding='utf-8')
        powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-File',
                                 str(script), str(source), str(executable)],
                                capture_output=True, timeout=60)
    else:
        compiler = shutil.which('cc')
        assert compiler, 'The source qualification environment must supply its native C compiler.'
        source = tmp_path / 'native-fixture.c'
        source.write_text(C_SOURCE, encoding='utf-8')
        result = subprocess.run([compiler, '-O2', str(source), '-o', str(executable)],
                                capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')[-1000:]
    (model / 'config.yaml').write_text('synthetic configuration\n', encoding='utf-8')
    (profiles / 'synthetic-profile.bin').write_bytes(b'not a real voice')
    (root / 'nvda_worker.py').write_text('# replaced by an original protocol fixture\n', encoding='utf-8')
    return root


def seal(root):
    path = root / 'installation.json'
    inventory = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in root.rglob('*') if p.is_file() and p != path}
    path.write_text(json.dumps({
        'schema_version': 1, 'engine': 'dordiai-voices', 'model_id': 'native-process-fixture',
        'revision': 'b' * 40, 'license': 'original-synthetic-test', 'license_accepted': True,
        'files': inventory, 'settings': {}}), encoding='utf-8')
    manifest = LocalModelManifest.load(path, engine='dordiai-voices')
    manifest.verify(require_complete=True)
    return manifest


def launch(root, policy):
    command = [str(Path(sys.executable).resolve()), '-I', '-B', '-c', OFFLINE_BOOTSTRAP]
    if policy is not None:
        command += ['--carr-native-russian', json.dumps(policy, sort_keys=True)]
    command.append(str(root / 'nvda_worker.py'))
    return _run(command, cwd=root, timeout=10)


WORKER_PREFIX = r'''
import json, os, pathlib, subprocess, sys
root = pathlib.Path(__file__).parent
model = root / 'models/PocketTTS/ru'
command = [str(model / 'pocket-ru.exe'), 'serve-pipe', '--config',
           str(model / 'config.yaml'), '--profiles', str(root / 'models/voices/native_profiles')]
'''


def test_exact_reviewed_pipe_command_executes_actual_native_child(native_installation):
    root = native_installation
    (root / 'nvda_worker.py').write_text(WORKER_PREFIX + r'''
commands = [(command, str(model))]
if os.name == 'nt':
    # Exercise the exact spelling emitted by the supplied dev13 worker.
    extended = list(command)
    for index in (0, 3, 5):
        extended[index] = '\\\\?\\' + extended[index]
    commands.append((extended, '\\\\?\\' + str(model)))
    # A package resolver may return the same selected prompt in normal form.
    mixed = list(extended)
    mixed[5] = command[5]
    commands.append((mixed, '\\\\?\\' + str(model)))
for arguments, directory in commands:
    result = subprocess.run(arguments, cwd=directory, capture_output=True, check=True, timeout=5)
    assert result.stdout.strip() == b'NATIVE_PIPE_FIXTURE_OK'
print('ACTUAL_NATIVE_CHILD_PASS', len(commands), flush=True)
''', encoding='utf-8')
    policy = native_russian_policy(seal(root), root, 'ru')
    expected = b'ACTUAL_NATIVE_CHILD_PASS 3' if os.name == 'nt' else b'ACTUAL_NATIVE_CHILD_PASS 1'
    assert launch(root, policy).strip() == expected


def test_native_child_is_still_denied_without_manifest_policy(native_installation):
    root = native_installation
    (root / 'nvda_worker.py').write_text(WORKER_PREFIX + r'''
try:
    subprocess.run(command, cwd=model, check=True, timeout=5)
except PermissionError:
    print('DENIED', flush=True)
else:
    raise AssertionError('The default process policy was widened.')
''', encoding='utf-8')
    seal(root)
    assert launch(root, None).strip() == b'DENIED'


def test_native_policy_keeps_other_arguments_programs_cwd_and_environment_denied(native_installation):
    root = native_installation
    (root / 'nvda_worker.py').write_text(WORKER_PREFIX + r'''
attempts = [
    (command + ['--extra'], model, None),
    ([command[0], 'other-mode', *command[2:]], model, None),
    ([command[0], *command[1:3], str(root/'another.yaml'), *command[4:]], model, None),
    ([command[0], *command[1:5], str(root/'other-profiles')], model, None),
    ([sys.executable, '-c', 'raise SystemExit(0)'], model, None),
    (command, root, None),
    (command, model, dict(os.environ)),
    ([str(model/'..'/'ru'/'pocket-ru.exe'), *command[1:]], model, None),
    ([command[0], *command[1:3], str(model/'..'/'ru'/'config.yaml'), *command[4:]], model, None),
    (command, model/'..'/'ru', None),
]
for arguments, working_directory, environment in attempts:
    try:
        subprocess.run(arguments, cwd=working_directory, env=environment, check=True, timeout=5)
    except PermissionError:
        continue
    raise AssertionError('Unreviewed process admission.')
try:
    subprocess.run(command, cwd=model, shell=True, check=True, timeout=5)
except PermissionError:
    pass
else:
    raise AssertionError('Shell execution was admitted.')
print('ELEVEN_VARIATIONS_DENIED', flush=True)
''', encoding='utf-8')
    policy = native_russian_policy(seal(root), root, 'ru')
    assert launch(root, policy).strip() == b'ELEVEN_VARIATIONS_DENIED'


def test_native_permission_does_not_open_python_network_access(native_installation):
    root = native_installation
    (root / 'nvda_worker.py').write_text(WORKER_PREFIX + r'''
import socket
try:
    socket.getaddrinfo('localhost', 9)
except PermissionError:
    print('NETWORK_DENIED', flush=True)
else:
    raise AssertionError('Network policy was widened.')
''', encoding='utf-8')
    policy = native_russian_policy(seal(root), root, 'ru')
    assert launch(root, policy).strip() == b'NETWORK_DENIED'


@pytest.mark.parametrize('name', ['pocket-ru.exe', 'config.yaml'])
def test_changed_child_asset_cannot_start(native_installation, name):
    root = native_installation
    (root / 'nvda_worker.py').write_text(
        WORKER_PREFIX + "\nsubprocess.run(command, cwd=model, check=True, timeout=5)\n", encoding='utf-8')
    policy = native_russian_policy(seal(root), root, 'ru')
    changed = root / 'models/PocketTTS/ru' / name
    changed.write_bytes(changed.read_bytes() + b'\nchanged after manifest admission')
    with pytest.raises(EngineUnavailable):
        launch(root, policy)


def test_hardlinked_child_is_not_admitted(native_installation, tmp_path):
    root = native_installation
    (root / 'nvda_worker.py').write_text(
        WORKER_PREFIX + "\nsubprocess.run(command, cwd=model, check=True, timeout=5)\n", encoding='utf-8')
    policy = native_russian_policy(seal(root), root, 'ru')
    os.link(root / 'models/PocketTTS/ru/pocket-ru.exe', tmp_path / 'shared-native.exe')
    with pytest.raises(EngineUnavailable):
        launch(root, policy)


def test_only_reviewed_manifest_assets_can_enable_native_russian(native_installation):
    root = native_installation
    manifest = seal(root)
    policy = native_russian_policy(manifest, root, 'ru')
    assert policy == native_russian_policy(manifest, root, 'en')
    assert policy is not None
    for language in ('uk', 'sk', 'ja'):
        assert native_russian_policy(manifest, root, language) is None
    config = root / 'models/PocketTTS/ru/config.yaml'
    config.unlink()
    manifest = seal(root)
    assert native_russian_policy(manifest, root, 'en') is None
    with pytest.raises(ModelManifestError, match='native Russian'):
        native_russian_policy(manifest, root, 'ru')


@pytest.mark.parametrize('policy', [
    {}, {'executable_sha256': 'a'*64},
    {'executable_sha256': 'a'*64, 'config_sha256': 'b'*64, 'command': 'anything'},
    {'executable_sha256': False, 'config_sha256': 'b'*64},
    {'executable_sha256': 'a'*63, 'config_sha256': 'b'*64},
])
def test_malformed_native_admission_never_executes_worker(native_installation, policy):
    root = native_installation
    marker = root.parent / 'worker-was-started.txt'
    (root / 'nvda_worker.py').write_text(
        'from pathlib import Path\nPath(' + repr(str(marker)) + ").write_text('started')\n",
        encoding='utf-8')
    with pytest.raises(EngineUnavailable):
        launch(root, policy)
    assert not marker.exists()


def test_exact_managed_prompt_directory_executes_and_other_directory_is_denied(native_installation):
    root = native_installation
    asset = root / 'models/voices/packages/managed-voice/1/prompt.bin'
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b'original synthetic managed voice state')
    (root / 'nvda_worker.py').write_text(WORKER_PREFIX + r'''
try:
    subprocess.run(command, cwd=model, check=True, timeout=5)
except PermissionError:
    pass
else:
    raise AssertionError('The built-in directory substituted for the selected managed directory.')
command[-1] = str(root / 'models/voices/packages/managed-voice/1')
result = subprocess.run(command, cwd=model, capture_output=True, check=True, timeout=5)
assert result.stdout.strip() == b'NATIVE_PIPE_FIXTURE_OK'
print('EXACT_MANAGED_NATIVE_CHILD_PASS', flush=True)
''', encoding='utf-8')
    policy = native_russian_policy(seal(root), root, 'ru', profile_asset=asset.relative_to(root).as_posix())
    assert launch(root, policy).strip() == b'EXACT_MANAGED_NATIVE_CHILD_PASS'


def test_managed_prompt_changed_after_admission_cannot_start_child(native_installation):
    root = native_installation
    asset = root / 'models/voices/packages/managed-voice/1/prompt.bin'
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b'original synthetic managed voice state')
    (root / 'nvda_worker.py').write_text(WORKER_PREFIX + r'''
command[-1] = str(root / 'models/voices/packages/managed-voice/1')
subprocess.run(command, cwd=model, check=True, timeout=5)
''', encoding='utf-8')
    policy = native_russian_policy(seal(root), root, 'ru', profile_asset=asset.relative_to(root).as_posix())
    asset.write_bytes(b'changed after metadata and manifest admission')
    with pytest.raises(EngineUnavailable):
        launch(root, policy)


def _native_hash_namespace(platform):
    """Exercise the shipped admission functions without executing a worker."""
    functions = [
        node for node in ast.parse(OFFLINE_BOOTSTRAP).body
        if isinstance(node, ast.FunctionDef)
        and node.name in {'identity', 'ordinary', 'checked_hash'}
    ]
    assert {node.name for node in functions} == {'identity', 'ordinary', 'checked_hash'}
    native_os = SimpleNamespace(
        name=platform, O_RDONLY=os.O_RDONLY,
        O_BINARY=getattr(os, 'O_BINARY', 0),
        O_NOFOLLOW=getattr(os, 'O_NOFOLLOW', 0),
        open=os.open, fdopen=os.fdopen, fstat=os.fstat,
    )
    namespace = {'os': native_os, 'stat': stat, 'hashlib': hashlib}
    exec(compile(ast.Module(body=functions, type_ignores=[]),
                 '<shipped native hash admission>', 'exec'), namespace)
    return namespace


def test_windows_native_hash_admits_filename_only_execute_bits(tmp_path):
    """Real file reads with the documented Windows path/fstat mode difference."""
    root = tmp_path.resolve(strict=True)
    executable = root / 'inert-fixture.exe'
    raw = b'original inert executable bytes; this fixture is never executed'
    executable.write_bytes(raw)
    executable.chmod(stat.S_IMODE(executable.stat().st_mode) | 0o111)
    namespace = _native_hash_namespace('nt')
    reads = []

    def without_filename_execute_bits(descriptor):
        info = os.fstat(descriptor)
        values = {name: getattr(info, name) for name in
                  ('st_dev', 'st_ino', 'st_mode', 'st_size',
                   'st_mtime_ns', 'st_ctime_ns', 'st_nlink')}
        values['st_mode'] &= ~0o111
        reads.append(info.st_ino)
        return SimpleNamespace(**values)

    namespace['os'].fstat = without_filename_execute_bits
    namespace['checked_hash'](executable, hashlib.sha256(raw).hexdigest(), 1024)
    assert len(reads) == 2
    with pytest.raises(PermissionError, match='checksum or identity changed'):
        namespace['checked_hash'](executable, '0' * 64, 1024)


def test_native_identity_keeps_all_other_metadata_and_posix_execute_bits():
    values = dict(st_dev=7, st_ino=41, st_mode=stat.S_IFREG | 0o666, st_size=11,
                  st_mtime_ns=123456789, st_ctime_ns=987654321, st_nlink=1)
    descriptor = SimpleNamespace(**values)
    pathname = SimpleNamespace(**dict(values, st_mode=values['st_mode'] | 0o111))
    windows = _native_hash_namespace('nt')['identity']
    assert windows(descriptor) == windows(pathname)
    for field, changed in (
        ('st_dev', 8), ('st_ino', 42), ('st_size', 12),
        ('st_mtime_ns', 123456788), ('st_ctime_ns', 987654320),
        ('st_nlink', 2), ('st_mode', stat.S_IFREG | 0o444),
        ('st_mode', stat.S_IFDIR | 0o777),
    ):
        assert windows(descriptor) != windows(
            SimpleNamespace(**dict(values, **{field: changed})))
    posix = _native_hash_namespace('posix')['identity']
    assert posix(descriptor) != posix(pathname)


def test_native_hash_still_refuses_a_different_opened_file(tmp_path):
    root = tmp_path.resolve(strict=True)
    selected = root / 'selected.exe'
    different = root / 'different.exe'
    raw = b'identical content does not grant another file identity'
    selected.write_bytes(raw)
    different.write_bytes(raw)
    namespace = _native_hash_namespace('nt')
    namespace['os'].open = lambda path, flags: os.open(different, flags)
    with pytest.raises(PermissionError, match='changed before reading'):
        namespace['checked_hash'](selected, hashlib.sha256(raw).hexdigest(), 1024)
