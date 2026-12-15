"""Exercise immutable-runtime launch policy without claiming a Windows install.

The subprocess harness runs the installer file unchanged. Only Windows platform
identification and environment creation/package installation are simulated; real
Python imports, bytecode writes and the production manifest verifier are used.
A separate test runs real venv/ensurepip bootstrap processes on the test host.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import types
import unittest
import venv
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]

INSTALL_HARNESS = r'''
import collections, hashlib, importlib.machinery, importlib.util, json
import logging, os, pathlib, platform, runpy, shlex, shutil, stat
import subprocess, sys, sysconfig, types
root = pathlib.Path(sys.argv[1])
real_run = subprocess.run

def probe(flags, name, environment, arguments=()):
    code = ('import importlib, json, sys; sys.path.insert(0, '
            + repr(str(root / 'runtime' / 'Lib'))
            + '); importlib.import_module(' + repr(name) + '); '
            + 'print(json.dumps({"dont_write": sys.dont_write_bytecode, '
              '"isolated": bool(sys.flags.isolated)}))')
    completed = real_run([sys.executable, *flags, '-c', code],
                         env=environment, capture_output=True, text=True, check=True)
    record = json.loads(completed.stdout)
    record['stage'] = name
    record['flags'] = flags
    record['arguments'] = arguments
    record['variables'] = {key: environment[key] for key in
        ('PYTHONNOUSERSITE', 'PYTHONSAFEPATH', 'PYTHONDONTWRITEBYTECODE', 'PIP_NO_INDEX',
         'PYTHONUTF8', 'PYTHONIOENCODING', 'PYTHONPATH', 'PYTHONHOME',
         'PIP_INDEX_URL', 'PIP_TRUSTED_HOST', 'PIP_CONFIG_FILE')
        if key in environment}
    with (root / 'child-processes.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(record) + '\n')
    return completed

class ProbeBuilder:
    def __init__(self, *, with_pip, clear, symlinks):
        self.with_pip = with_pip

    def create(self, destination):
        scripts = pathlib.Path(destination) / 'Scripts'
        scripts.mkdir()
        (scripts / 'python.exe').write_bytes(b'synthetic interpreter location')
        if self.with_pip:
            # CPython venv's ensurepip subprocess has no -I/-B; it inherits env.
            probe([], 'bootstrap_runtime_probe', dict(sys.modules['os'].environ))

class VenvLoader(importlib.machinery.SourceFileLoader):
    def exec_module(self, module):
        super().exec_module(module)
        module.EnvBuilder = ProbeBuilder

class VenvFinder:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'venv':
            source = root / 'runtime' / 'Lib' / 'venv' / '__init__.py'
            return importlib.util.spec_from_file_location(
                fullname, source, loader=VenvLoader(fullname, str(source)),
                submodule_search_locations=[str(source.parent)])

def package_process(command, **kwargs):
    marker = command.index('-m')
    stage = {'ensurepip': 'bootstrap_runtime_probe', 'pip': 'pip_runtime_probe',
             'carr_library.native_checks': 'native_runtime_probe',
             'carr_library': 'application_runtime_probe'}[command[marker + 1]]
    if command[marker + 1] == 'pip' and command[-1] == 'check':
        stage = 'pip_check_runtime_probe'
    result = probe(command[1:marker], stage, kwargs['env'],
                   command[marker:] if command[marker + 1] == 'ensurepip' else ())
    if stage == 'native_runtime_probe' and kwargs['env'].get('CARR_TEST_FAIL_NATIVE') == '1':
        raise subprocess.CalledProcessError(1, command)
    return result

# Keep pathlib bound to the host filesystem while the installer's Windows gate
# sees the intended target. No native Windows execution is represented here.
windows_os = types.ModuleType('os')
windows_os.__dict__.update(os.__dict__)
windows_os.name = 'nt'
windows_os.environ = dict(os.environ)
windows_os.environ['LOCALAPPDATA'] = str(root.parent / 'private-data')
sys.modules['os'] = windows_os
platform.architecture = lambda: ('64bit', '')
version = collections.namedtuple('Version', 'major minor micro releaselevel serial')
sys.version_info = version(3, 11, 18, 'final', 0)
sys.meta_path.insert(0, VenvFinder())
subprocess.run = package_process
runpy.run_path(str(root / 'install_windows.py'), run_name='__main__')
'''


def installer_module():
    path = ROOT / 'packaging' / 'install_windows.py'
    module = types.ModuleType('installer_under_test')
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


def launcher_flags(name):
    """Use each supplied Python invocation's actual options in a subprocess."""
    commands = []
    for line in (ROOT / 'packaging' / name).read_text().splitlines():
        match = re.match(r'\s*(?:"[^"]*python\.exe"|py\s+-3\.11)\s+(.*)',
                         line, flags=re.IGNORECASE)
        if match:
            flags = []
            tokens = iter(shlex.split(match[1], posix=False))
            for token in tokens:
                if token in ('-m', '-c') or not token.startswith('-'):
                    break
                flags.append(token)
                if token in ('-X', '-W'):
                    flags.append(next(tokens))
            commands.append(flags)
    if not commands:
        raise AssertionError('No Python invocation found in ' + name)
    return commands


def locked_wheel_fixture(root):
    """Seal a metadata-only wheel; package installation is always intercepted."""
    path = root / 'wheelhouse/universal_research_library-1.0-py3-none-any.whl'
    path.parent.mkdir(parents=True, exist_ok=True)
    prefix = 'universal_research_library-1.0.dist-info/'
    with ZipFile(path, 'w') as archive:
        archive.writestr(prefix + 'METADATA',
                         'Metadata-Version: 2.3\nName: universal-research-library\nVersion: 1.0\n')
        archive.writestr(prefix + 'WHEEL',
                         'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
        archive.writestr(prefix + 'RECORD',
                         ''.join(prefix + name + ',,\n' for name in ('METADATA', 'WHEEL', 'RECORD')))
    (root / 'install.lock').write_bytes(
        ('universal-research-library==1.0 --hash=sha256:'
         + hashlib.sha256(path.read_bytes()).hexdigest() + '\n').encode('ascii'))


def fixture(root):
    root.mkdir()
    for name in ('install_windows.py', 'Install.cmd', 'ResearchLibrary.cmd',
                 'CheckInstallation.cmd'):
        (root / name).write_bytes((ROOT / 'packaging' / name).read_bytes())
    for name in ('README.txt', 'runtime/python.exe'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'synthetic bundle file')
    locked_wheel_fixture(root)
    source = root / 'runtime' / 'Lib' / 'venv' / '__init__.py'
    source.parent.mkdir(parents=True)
    source.write_bytes(Path(importlib.util.find_spec('venv').origin).read_bytes())
    for name in ('bootstrap_runtime_probe', 'pip_runtime_probe', 'pip_check_runtime_probe',
                 'native_runtime_probe', 'application_runtime_probe'):
        (source.parent.parent / (name + '.py')).write_text('VALUE = 1\n')
    files = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in root.rglob('*') if p.is_file()}
    (root / 'bundle-manifest.json').write_text(json.dumps(
        {'schema': 1, 'bundled_python': True, 'files': files}), encoding='utf-8')
    return root


class InstallBytecodeTests(unittest.TestCase):
    def run_installer(self, root, flags, *, fail_native=False):
        environment = {k: v for k, v in os.environ.items() if not k.upper().startswith('PYTHON')}
        # Deliberately start with an environment that permits bytecode writing.
        environment['PYTHONDONTWRITEBYTECODE'] = ''
        if fail_native:
            environment['CARR_TEST_FAIL_NATIVE'] = '1'
        return subprocess.run([sys.executable, *flags, '-c', INSTALL_HARNESS, str(root)],
                              capture_output=True, text=True, env=environment)

    def check_install_twice(self, flags):
        with tempfile.TemporaryDirectory(prefix='installer-bytecode-') as temp:
            root = fixture(Path(temp) / 'bundle')
            installer = installer_module()
            installer.verify(root)
            first = self.run_installer(root, flags)
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            installer.verify(root)
            records = [json.loads(line) for line in
                       (root / 'child-processes.jsonl').read_text().splitlines()]
            self.assertEqual([row['stage'] for row in records],
                             ['bootstrap_runtime_probe', 'pip_runtime_probe',
                              'pip_check_runtime_probe', 'native_runtime_probe',
                              'application_runtime_probe'])
            self.assertTrue(all(row['dont_write'] for row in records), records)
            self.assertFalse(list((root / 'runtime').rglob('*.pyc')))
            second = self.run_installer(root, flags)
            self.assertEqual(second.returncode, 1, second.stdout + second.stderr)
            self.assertIn('already has an environment', second.stderr)
            installer.verify(root)

    def test_installer_launcher_first_and_repeat_run_preserve_runtime(self):
        for flags in launcher_flags('Install.cmd'):
            with self.subTest(flags=flags):
                self.check_install_twice(flags)

    def test_direct_installer_disables_bytecode_before_importing_venv(self):
        self.check_install_twice(['-I'])

    def test_native_dependency_failure_prevents_application_and_success_message(self):
        with tempfile.TemporaryDirectory(prefix='installer-native-failure-') as temp:
            root = fixture(Path(temp) / 'bundle')
            result = self.run_installer(root, launcher_flags('Install.cmd')[0], fail_native=True)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertNotIn('Installation complete.', result.stdout)
            records = [json.loads(line) for line in
                       (root / 'child-processes.jsonl').read_text().splitlines()]
            self.assertEqual([row['stage'] for row in records],
                             ['bootstrap_runtime_probe', 'pip_runtime_probe',
                              'pip_check_runtime_probe', 'native_runtime_probe'])
            installer_module().verify(root)

    def test_application_and_diagnostic_launchers_do_not_modify_runtime(self):
        for name in ('ResearchLibrary.cmd', 'CheckInstallation.cmd'):
            for flags in launcher_flags(name):
                with self.subTest(launcher=name, flags=flags), tempfile.TemporaryDirectory() as temp:
                    root = fixture(Path(temp) / 'bundle')
                    code = ('import sys; sys.path.insert(0, '
                            + repr(str(root / 'runtime' / 'Lib'))
                            + '); import application_runtime_probe')
                    environment = {k: v for k, v in os.environ.items()
                                   if not k.upper().startswith('PYTHON')}
                    subprocess.run([sys.executable, *flags, '-c', code], check=True, env=environment)
                    installer_module().verify(root)

    def test_real_venv_ensurepip_and_nested_pip_inherit_bytecode_policy(self):
        original_builder = venv.EnvBuilder
        with tempfile.TemporaryDirectory(prefix='real-bootstrap-') as temp:
            root = Path(temp)
            bundle = fixture(root / 'bundle')
            completed = self.run_installer(bundle, launcher_flags('Install.cmd')[0])
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            operations = [json.loads(line) for line in
                          (bundle / 'child-processes.jsonl').read_text().splitlines()]
            bootstrap, = [row for row in operations if row['stage'] == 'bootstrap_runtime_probe']
            log = root / 'bootstrap-processes.jsonl'

            class RecordingBuilder(original_builder):
                def setup_python(self, context):
                    super().setup_python(context)
                    self.executable = context.env_exec_cmd
                    site_packages = Path(self._venv_path(context.env_dir, 'purelib'))
                    site_packages.mkdir(parents=True, exist_ok=True)
                    (site_packages / 'bootstrap_probe.py').write_text('VALUE = 1\n')
                    (site_packages / 'sitecustomize.py').write_text(
                        'import json, sys, bootstrap_probe\n'
                        'with open(' + repr(str(log)) + ', "a", encoding="utf-8") as stream:\n'
                        '    stream.write(json.dumps({"dont_write": sys.dont_write_bytecode, '
                        '"isolated": bool(sys.flags.isolated), "no_user_site": bool(sys.flags.no_user_site), '
                        '"safe_path": bool(sys.flags.safe_path)}) + "\\n")\n')

            builder = RecordingBuilder(with_pip=False, clear=False, symlinks=False)
            builder.create(root / 'venv')
            environment = {k: v for k, v in os.environ.items()
                           if not k.upper().startswith(('PYTHON', 'PIP_'))}
            environment.update(bootstrap['variables'])
            # These options and controlled variables came from executing the
            # actual installer; now exercise real ensurepip and its nested pip.
            subprocess.run([builder.executable, *bootstrap['flags'], *bootstrap['arguments']],
                           check=True, capture_output=True, text=True, env=environment)
            records = [json.loads(line) for line in log.read_text().splitlines()]
            self.assertGreaterEqual(len(records), 2, records)
            self.assertTrue(all(row['dont_write'] and row['no_user_site'] and row['safe_path']
                                for row in records), records)
            self.assertFalse(list((root / 'venv').rglob('bootstrap_probe.*.pyc')))


@pytest.mark.parametrize('fail_stage', [None, 'ensurepip', 'pip', 'pip-check',
                                      'carr_library.native_checks', 'carr_library'])
def test_install_completion_lifecycle(tmp_path, fail_stage):
    source = ROOT / 'packaging' / 'install_windows.py'
    root = tmp_path / 'Program Ω'
    root.mkdir()
    data = tmp_path / 'Data Ω' / 'Universal Research Library'
    data.mkdir(parents=True)
    sentinel = data / 'private.sqlite'
    sentinel.write_bytes(b'private synthetic research')
    for name in ['install_windows.py', 'Install.cmd', 'ResearchLibrary.cmd',
                 'CheckInstallation.cmd', 'README.txt']:
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(source.read_bytes() if name == 'install_windows.py' else b'fixture')
    locked_wheel_fixture(root)
    files = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in root.rglob('*') if p.is_file()}
    (root / 'bundle-manifest.json').write_text(json.dumps({'schema': 1, 'files': files}))
    spec = importlib.util.spec_from_file_location('installer', root / 'install_windows.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.os = types.SimpleNamespace(**{**vars(os), 'name': 'nt',
        'environ': {**os.environ, 'LOCALAPPDATA': str(data.parent)}})
    module.sys = types.SimpleNamespace(version_info=(3, 11, 18))
    module.platform = types.SimpleNamespace(architecture=lambda: ('64bit', ''))
    dest = root / '.venv'
    marker = dest / '.installation-complete'
    calls = []

    class Builder:
        def __init__(self, **kwargs):
            pass

        def create(self, path):
            (path / 'Scripts').mkdir()
            (path / 'Scripts/python.exe').write_bytes(b'executable placeholder')

    def run(command, **kwargs):
        assert not marker.exists()
        stage = command[command.index('-m') + 1]
        if stage == 'pip' and command[-1] == 'check':
            stage = 'pip-check'
        calls.append(stage)
        if stage == fail_stage:
            raise subprocess.CalledProcessError(1, command)

    module.venv = types.SimpleNamespace(EnvBuilder=Builder)
    module.subprocess = types.SimpleNamespace(run=run)
    if fail_stage:
        with pytest.raises(subprocess.CalledProcessError):
            module.main()
        assert not marker.exists()
        assert calls[-1] == fail_stage
    else:
        assert module.main() == 0
        assert marker.is_file()
        assert calls == ['ensurepip', 'pip', 'pip-check', 'carr_library.native_checks', 'carr_library']
    assert (dest / 'Scripts/python.exe').exists()
    with pytest.raises(RuntimeError, match='already has an environment'):
        module.main()
    assert marker.exists() == (fail_stage is None)
    assert sentinel.read_bytes() == b'private synthetic research'
    module.verify(root)


@pytest.mark.parametrize('name', ['ResearchLibrary.cmd', 'CheckInstallation.cmd'])
def test_launcher_requires_completion_before_python(name):
    launcher = (ROOT / 'packaging' / name).read_text(encoding='utf-8')
    guard = 'if not exist "%~dp0.venv\\.installation-complete" (\n'
    start = launcher.index(guard)
    end = launcher.index('\n)', start)
    assert 'exit /b 1' in launcher[start:end]
    assert 'fresh package' in launcher[start:end]
    invocations = [line for line in launcher.splitlines()
                   if line.lstrip().startswith('"%~dp0.venv\\Scripts\\python.exe" ')]
    assert invocations
    assert all(launcher.index(line) > end for line in invocations)


def test_real_offline_ensurepip_preserves_utf8_in_nested_pip_under_unicode_temp(tmp_path):
    """Use production argv/env, then run real ensurepip and its nested pip."""
    bundle = fixture(tmp_path / 'Offline bundle Ω')
    temporary = tmp_path / 'Тимчасові файли Ω'
    temporary.mkdir()
    environment = dict(os.environ, TEMP=str(temporary), TMP=str(temporary), TMPDIR=str(temporary),
                       PYTHONUTF8='0', PYTHONIOENCODING='ascii:strict',
                       PYTHONPATH='untrusted-python-path', PYTHONHOME='untrusted-python-home',
                       PIP_INDEX_URL='https://untrusted.invalid/simple',
                       PIP_TRUSTED_HOST='untrusted.invalid', PIP_CONFIG_FILE='untrusted-pip.ini')
    captured = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c',
                               INSTALL_HARNESS, str(bundle)], env=environment,
                              capture_output=True, encoding='utf-8', timeout=30)
    assert captured.returncode == 0, captured.stdout + captured.stderr
    operations = [json.loads(line) for line in
                  (bundle / 'child-processes.jsonl').read_text(encoding='utf-8').splitlines()]
    bootstrap, = [row for row in operations if row['stage'] == 'bootstrap_runtime_probe']
    variables = bootstrap['variables']
    assert not {'PYTHONIOENCODING', 'PYTHONPATH', 'PYTHONHOME',
                'PIP_INDEX_URL', 'PIP_TRUSTED_HOST'} & variables.keys()
    assert variables['PIP_CONFIG_FILE'] == os.devnull
    assert variables['PIP_NO_INDEX'] == '1'
    assert all(variables[key] == '1' for key in
               ('PYTHONNOUSERSITE', 'PYTHONSAFEPATH', 'PYTHONDONTWRITEBYTECODE'))

    target = tmp_path / 'Справжнє середовище Ω'
    builder = venv.EnvBuilder(with_pip=False, clear=False, symlinks=False)
    builder.create(target)
    executable = target / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    packages = Path(builder._venv_path(str(target), 'purelib'))
    log = tmp_path / 'actual-ensurepip-processes.jsonl'
    (packages / 'unicode_bootstrap_probe.py').write_text('VALUE = 1\n', encoding='utf-8')
    (packages / 'sitecustomize.py').write_text(
        'import json, os, sys, unicode_bootstrap_probe\n'
        'with open(' + repr(str(log)) + ', "a", encoding="utf-8") as stream:\n'
        '    stream.write(json.dumps({"utf8_mode": sys.flags.utf8_mode, '
        '"stdout_encoding": sys.stdout.encoding, "dont_write": sys.dont_write_bytecode, '
        '"no_user_site": bool(sys.flags.no_user_site), "safe_path": bool(sys.flags.safe_path), '
        '"temporary": os.environ.get("TEMP")}) + "\\n")\n', encoding='utf-8')
    child_environment = {key: value for key, value in environment.items()
                         if not key.upper().startswith(('PYTHON', 'PIP_'))}
    child_environment.update(variables)
    # The caller's -X utf8 is deliberately not copied to the nested process:
    # ensurepip itself creates that child, just as in the actual offline install.
    installed = subprocess.run([str(executable), *bootstrap['flags'], *bootstrap['arguments']],
                               env=child_environment, capture_output=True,
                               encoding='utf-8', timeout=120)
    assert installed.returncode == 0, installed.stdout + installed.stderr
    records = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
    assert len(records) >= 2, records
    assert all(row['utf8_mode'] == 1 and row['stdout_encoding'] == 'utf-8'
               for row in records), records
    assert all(row['dont_write'] and row['no_user_site'] and row['safe_path']
               and row['temporary'] == str(temporary) for row in records), records
    assert not list(target.rglob('unicode_bootstrap_probe.*.pyc'))
    checked = subprocess.run([str(executable), '-I', '-B', '-X', 'utf8', '-m', 'pip', '--version'],
                             env=child_environment, capture_output=True,
                             encoding='utf-8', timeout=30, check=True)
    assert str(target).casefold() in checked.stdout.casefold()
    installer_module().verify(bundle)


if __name__ == '__main__':
    unittest.main()
