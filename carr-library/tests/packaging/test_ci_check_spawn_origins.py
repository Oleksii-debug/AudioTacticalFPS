"""Exercise the required-test runner with real spawned interpreters and packages."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import textwrap
import venv

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'ci_check.py'


@pytest.mark.parametrize(('installed', 'shadow_tests'), [
    pytest.param(False, True, id='source-with-unrelated-tests-package'),
    pytest.param(True, False, id='installed-spawned-package-origins'),
    pytest.param(True, True, id='installed-with-unrelated-tests-package'),
])
def test_spawn_keeps_package_origins_and_checkout_helpers(tmp_path, installed, shadow_tests):
    root = tmp_path / 'checkout'
    (root / 'scripts').mkdir(parents=True)
    shutil.copyfile(SCRIPT, root / 'scripts/ci_check.py')
    owners = root / 'src/carr_library/audio'
    owners.mkdir(parents=True)
    for name in ('capture_process.py', 'capture_types.py', 'cleanup.py', 'windows_job.py'):
        shutil.copyfile(SCRIPT.parents[1] / 'src/carr_library/audio' / name, owners / name)

    fresh = tmp_path / 'installed-environment'
    venv.EnvBuilder(with_pip=False, system_site_packages=True).create(fresh)
    python = fresh / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    site = Path(subprocess.check_output([
        str(python), '-I', '-B', '-c',
        'import sysconfig; print(sysconfig.get_path("purelib"))',
    ], text=True).strip())
    # Reuse the test runner's dependencies without installing the application
    # into that shared environment. Both small application roots live here.
    # CPython 3.11 reads .pth files with the Windows locale even in UTF-8 mode.
    # Keep the exact dependency path and append order using an ASCII literal.
    # The venv startup can process this file twice, so retain path deduplication.
    (site / 'test_dependencies.pth').write_text(
        'import sys; dependency_path = ' + ascii(sysconfig.get_path('purelib')) + '; '
        'sys.path.append(dependency_path) if dependency_path not in sys.path else None\n',
        encoding='ascii')
    for package, source in [('carr_library', root / 'src/carr_library'),
                            ('bootstrap', root / 'bootstrap')]:
        for directory in (source, site / package):
            directory.mkdir(parents=True, exist_ok=True)
            (directory / '__init__.py').write_text('', encoding='utf-8')
            (directory / 'origin.py').write_text(
                'from pathlib import Path\nORIGIN = str(Path(__file__).resolve())\n', encoding='utf-8')
    (root / 'pyproject.toml').write_text(textwrap.dedent('''\
        [tool.setuptools]
        packages = ["carr_library", "bootstrap"]
        [tool.pytest.ini_options]
        pythonpath = ["src", "."]
    '''), encoding='utf-8')
    tests = root / 'tests'
    tests.mkdir()
    (tests / '__init__.py').write_text('', encoding='utf-8')
    (tests / 'helpers.py').write_text('TOKEN = "checkout helper"\n', encoding='utf-8')
    if shadow_tests:
        foreign = site / 'tests'
        foreign.mkdir()
        (foreign / '__init__.py').write_text('UNRELATED_DEPENDENCY = True\n', encoding='utf-8')
        (foreign / 'helpers.py').write_text('TOKEN = "unrelated dependency"\n', encoding='utf-8')

    expected = {
        'carr_library': str((site / 'carr_library/origin.py' if installed
                             else root / 'src/carr_library/origin.py').resolve()),
        'bootstrap': str((site / 'bootstrap/origin.py' if installed
                          else root / 'bootstrap/origin.py').resolve()),
        'helper': str((tests / 'helpers.py').resolve()),
    }
    fixture = '''\
import json
from multiprocessing import get_context
import os
from pathlib import Path
import pytest
from tests import helpers

REPORT_ROOT = Path(__REPORT_ROOT__)
EXPECTED = __EXPECTED__

def child(report, abrupt):
    from carr_library import origin as application
    from bootstrap import origin as bootstrap
    from tests import helpers as child_helpers
    Path(report).write_text(json.dumps({
        'carr_library': application.ORIGIN,
        'bootstrap': bootstrap.ORIGIN,
        'helper': str(Path(child_helpers.__file__).resolve()),
        'token': child_helpers.TOKEN,
        'pid': os.getpid(),
    }), encoding='utf-8')
    if abrupt:
        os._exit(73)

@pytest.mark.parametrize('abrupt', [False, True])
def test_real_spawn(abrupt):
    assert helpers.TOKEN == 'checkout helper'
    report = REPORT_ROOT / ('abrupt.json' if abrupt else 'normal.json')
    process = get_context('spawn').Process(target=child, args=(str(report), abrupt))
    process.start()
    try:
        process.join(20)
        assert not process.is_alive()
        assert process.exitcode == (73 if abrupt else 0)
    finally:
        if process.is_alive():
            process.kill()
            process.join(10)
        process.close()
    result = json.loads(report.read_text(encoding='utf-8'))
    assert result['pid'] != os.getpid()
    assert result['token'] == 'checkout helper'
    assert {name: result[name] for name in EXPECTED} == EXPECTED
'''
    fixture = fixture.replace('__REPORT_ROOT__', repr(str(root))).replace('__EXPECTED__', repr(expected))
    (tests / 'test_spawn_fixture.py').write_text(fixture, encoding='utf-8')
    environment = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1')
    for name in ('PYTHONPATH', 'PYTHONHOME', 'PYTEST_ADDOPTS', 'PYTEST_PLUGINS'):
        environment.pop(name, None)
    command = [str(python), *(['-I', '-B'] if installed else ['-B']),
               str(root / 'scripts/ci_check.py'), *(['--installed'] if installed else []),
               'tests/test_spawn_fixture.py']
    result = subprocess.run(command, cwd=root, env=environment,
                            capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'junit_passed=2, failed=0, skipped=0, pytest_exit=0' in result.stdout
    if installed:
        assert '4 declared Python files' in result.stdout
    for name in ('normal.json', 'abrupt.json'):
        report = json.loads((root / name).read_text(encoding='utf-8'))
        assert {key: report[key] for key in expected} == expected

