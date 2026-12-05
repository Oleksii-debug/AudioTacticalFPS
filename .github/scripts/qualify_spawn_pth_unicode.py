"""Finite Windows diagnostic for the existing three spawn-origin cases."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

SOURCE = '913597ebb1f7175a8883ed7ddd954b4a5a719743'
FIXTURE = 'carr-library/tests/packaging/test_ci_check_spawn_origins.py'
FIXTURE_BLOB = 'e45c328a343fc69731d13b7db96f91357ad1e87a'
CONTROLS = {
    '.github/scripts/qualify_spawn_pth_unicode.py',
    '.github/workflows/res15-spawn-pth-native.yml',
}
MODULE = 'tests/packaging/test_ci_check_spawn_origins.py'
PARAMETERS = (
    'source-with-unrelated-tests-package',
    'installed-spawned-package-origins',
    'installed-with-unrelated-tests-package',
)


def main() -> int:
    assert os.name == 'nt' and sys.version_info[:2] == (3, 11)
    root = Path(__file__).resolve().parents[2]
    project = root / 'carr-library'
    output = root / 'spawn-pth-diagnostic-results'
    output.mkdir()
    started = time.monotonic()

    def git(*args: str) -> str:
        return subprocess.check_output(['git', '-C', str(root), *args],
                                       text=True, encoding='utf-8', timeout=30).strip()

    head = git('rev-parse', 'HEAD')
    assert git('show', '-s', '--format=%P', head).split() == [SOURCE]
    assert set(git('diff', '--name-only', SOURCE, head).splitlines()) == CONTROLS
    assert git('rev-parse', SOURCE + ':' + FIXTURE) == FIXTURE_BLOB
    assert git('hash-object', str(root / FIXTURE)) == FIXTURE_BLOB
    assert not git('diff', '--name-only', 'HEAD')
    work = Path(os.environ['RUNNER_TEMP']) / 'res15-spawn-pth-diagnostic'
    work.mkdir()
    source_environment = work / 'source-environment'
    installed_environment = work / 'Owner Resonance Україна' / 'bundle' / '.venv'
    wheels = work / 'dependency-wheels'
    wheels.mkdir()
    application_wheels = output / 'wheel'
    application_wheels.mkdir()
    records = []

    def run(label: str, command: list[str], timeout: int = 180, cwd: Path = project):
        log = output / (label + '.txt')
        then = time.monotonic()
        try:
            with log.open('xb') as stream:
                result = subprocess.run(command, cwd=cwd, stdout=stream,
                                        stderr=subprocess.STDOUT, timeout=timeout, check=False)
        except BaseException:
            print(log.read_text(encoding='utf-8', errors='backslashreplace'), flush=True)
            raise
        record = {'label': label, 'command': command, 'exit': result.returncode,
                  'seconds': round(time.monotonic() - then, 3),
                  'log_sha256': hashlib.sha256(log.read_bytes()).hexdigest()}
        records.append(record)
        (output / 'commands.json').write_text(json.dumps(records, indent=2) + '\n', encoding='utf-8')
        print(log.read_text(encoding='utf-8', errors='backslashreplace'), flush=True)
        assert result.returncode == 0, record
        return log

    clean_base = "import importlib.util,sys; assert importlib.util.find_spec('pytest') is None; print(sys.version)"
    run('base-without-pytest', [sys.executable, '-I', '-B', '-c', clean_base])
    run('source-environment', [sys.executable, '-I', '-B', '-m', 'venv', '--copies', str(source_environment)])
    source_python = str(source_environment / 'Scripts/python.exe')
    requirements = ['pytest==9.0.2', 'setuptools==84.2.1', 'wheel==0.48.0']
    run('download-dependencies', [source_python, '-I', '-B', '-X', 'utf8', '-m', 'pip',
        'download', '--only-binary=:all:', '--dest', str(wheels), *requirements])
    run('source-dependencies', [source_python, '-I', '-B', '-X', 'utf8', '-m', 'pip',
        'install', '--no-index', '--only-binary=:all:', '--find-links', str(wheels), *requirements])
    source_log = run('source-three', [source_python, '-B', '-X', 'utf8',
        'scripts/ci_check.py', MODULE], timeout=300)
    run('build-wheel', [source_python, '-I', '-B', '-X', 'utf8', '-m', 'pip', 'wheel',
        '--no-deps', '--no-build-isolation', '--wheel-dir', str(application_wheels), '.'])
    wheel, = application_wheels.glob('*.whl')
    verify = (
        "import json,runpy,sys; from pathlib import Path; "
        "verify=runpy.run_path('packaging/source_wheel.py')['verify_application_wheel']; "
        "proof=verify(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]); "
        "Path(sys.argv[4]).write_text(json.dumps(proof,indent=2)+'\\n',encoding='utf-8'); "
        "print(json.dumps(proof))"
    )
    run('wheel-source-proof', [source_python, '-I', '-B', '-X', 'utf8', '-c', verify,
        str(wheel), str(root), SOURCE, str(output / 'wheel-source-proof.json')])
    run('installed-environment', [sys.executable, '-I', '-B', '-m', 'venv', '--copies', str(installed_environment)])
    installed_python = str(installed_environment / 'Scripts/python.exe')
    run('installed-dependencies', [installed_python, '-I', '-B', '-X', 'utf8', '-m', 'pip',
        'install', '--no-index', '--only-binary=:all:', '--find-links', str(wheels), 'pytest==9.0.2'])
    run('install-original-wheel', [installed_python, '-I', '-B', '-X', 'utf8', '-m', 'pip',
        'install', '--no-index', '--no-deps', str(wheel)])

    reproduction = r'''
import importlib.util, json, locale, os, pathlib, subprocess, sys, sysconfig, venv
root = pathlib.Path(sys.argv[1])
parent_dependencies = pathlib.Path(sysconfig.get_path('purelib'))
assert 'Україна' in str(parent_dependencies)
assert pathlib.Path(importlib.util.find_spec('pytest').origin).is_relative_to(parent_dependencies)
venv.EnvBuilder(with_pip=False, system_site_packages=True).create(root)
child = root / 'Scripts/python.exe'
site = pathlib.Path(subprocess.check_output([str(child), '-I', '-B', '-c',
    'import sysconfig; print(sysconfig.get_path("purelib"))'], text=True, encoding='utf-8').strip())
pth = site / 'test_dependencies.pth'
probe = ('import importlib.util,json,locale,sys; '
         'spec=importlib.util.find_spec("pytest"); '
         'print(json.dumps({"encoding":locale.getencoding(),"utf8_mode":sys.flags.utf8_mode,'
         '"pytest":None if spec is None else spec.origin,"sys_path":sys.path}))')
def observe():
    return json.loads(subprocess.check_output([str(child), '-I', '-B', '-X', 'utf8=0', '-c', probe],
        text=True, encoding='ascii', timeout=30))
pth.write_text(str(parent_dependencies) + '\n', encoding='utf-8')
before = observe()
assert before['encoding'].lower() == 'cp1252' and before['utf8_mode'] == 0
assert before['pytest'] is None and str(parent_dependencies) not in before['sys_path'], before
pth.write_text('import sys; dependency_path = ' + ascii(str(parent_dependencies)) + '; '
    'sys.path.append(dependency_path) if dependency_path not in sys.path else None\n', encoding='ascii')
after = observe()
assert after['encoding'].lower() == 'cp1252' and after['utf8_mode'] == 0
assert pathlib.Path(after['pytest']).is_relative_to(parent_dependencies), after
assert after['sys_path'].count(str(parent_dependencies)) == 1, after
assert [p for p in after['sys_path'] if p != str(parent_dependencies)] == before['sys_path'], (before,after)
assert after['sys_path'].index(str(parent_dependencies)) == after['sys_path'].index(str(site)) + 1, after
result = {'status':'PASS','parent_dependencies':str(parent_dependencies),'before':before,'after':after,
          'scope':'Actual CPython3.11 Windows fresh venv and Unicode installed-parent dependency directory'}
pathlib.Path(sys.argv[2]).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result))
'''
    run('actual-cp1252-pth-reproduction', [installed_python, '-I', '-B', '-X', 'utf8', '-c',
        reproduction, str(work / 'original-pth-fresh-environment'), str(output / 'pth-reproduction.json')])
    installed_log = run('installed-three', [installed_python, '-I', '-B', '-X', 'utf8',
        'scripts/ci_check.py', '--installed', MODULE], timeout=300)
    expected = {MODULE + '::test_spawn_keeps_package_origins_and_checkout_helpers[' + name + ']'
                for name in PARAMETERS}
    for log in (source_log, installed_log):
        raw = log.read_text(encoding='utf-8')
        assert 'junit_passed=3, failed=0, skipped=0, pytest_exit=0' in raw
        nodes = re.findall(r'^(tests/\S+) PASSED \[', raw, re.MULTILINE)
        assert len(nodes) == 3 and set(nodes) == expected, nodes
    assert git('hash-object', str(root / FIXTURE)) == FIXTURE_BLOB
    assert not git('diff', '--name-only', 'HEAD')
    result = {'status':'PASS','source':SOURCE,'diagnostic_commit':head,'fixture_blob':FIXTURE_BLOB,
              'source_cases':3,'installed_cases':3,'identical_case_ids':sorted(expected),
              'python':sys.version,'seconds':round(time.monotonic()-started,3),
              'owner_installation':'NOT_RUN','nvda':'NOT_RUN','product_release':'NOT_RUN',
              'scope':'Finite spawn fixture source and Unicode installed-parent diagnostic only'}
    (output / 'result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result),flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
