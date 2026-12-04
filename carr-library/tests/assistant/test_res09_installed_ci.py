"""Test the scoped native matrix without changing common strict CI."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import res09_installed_ci as policy
sys.path.pop(0)


def fixture(*, excluded=True):
    allowed = policy.windows_exclusions()
    names = list(allowed) + [f'test_control[{i}]' for i in range(policy.EXPECTED_CASES - len(allowed))]
    cases = [ET.Element('testcase', classname='tests.assistant.' + policy.MODULE, name=name)
             for name in names]
    if excluded:
        for case in cases:
            if case.get('name') in allowed:
                ET.SubElement(case, 'skipped', type='pytest.skip', message=allowed[case.get('name')])
    return cases


def test_exact_native_matrix():
    assert len(policy.windows_exclusions()) == 44
    assert policy.verify_cases(fixture(), windows=True) == (416, policy.windows_exclusions())
    assert policy.verify_cases(fixture(excluded=False), windows=False) == (460, {})
    assert policy.verify_cases(fixture(excluded=False), windows=True) == (460, {})


@pytest.mark.parametrize('kind', ('linux_skip', 'unexpected_skip', 'reason', 'xfail',
                                  'failure', 'error', 'duplicate', 'missing', 'owner',
                                  'missing_named_case', 'extra'))
def test_invalid_report_is_rejected(kind):
    cases = fixture()
    if kind == 'unexpected_skip':
        ET.SubElement(cases[-1], 'skipped', type='pytest.skip', message='FIFO not available on this platform.')
    elif kind == 'reason':
        cases[0].find('skipped').set('message', 'Unrelated reason.')
    elif kind == 'xfail':
        cases[0].find('skipped').set('type', 'pytest.xfail')
    elif kind in ('failure', 'error'):
        ET.SubElement(cases[-1], kind)
    elif kind == 'duplicate':
        cases[-1].set('name', cases[-2].get('name'))
    elif kind == 'missing':
        cases.pop()
    elif kind == 'owner':
        cases[-1].set('classname', 'other_module')
    elif kind == 'missing_named_case':
        cases[0].set('name', 'test_replacement')
        cases[0].remove(cases[0].find('skipped'))
    elif kind == 'extra':
        cases.append(ET.Element('testcase', classname=policy.MODULE, name='test_extra'))
    with pytest.raises(ValueError):
        policy.verify_cases(cases, windows=kind != 'linux_skip')


def test_partial_native_exclusion_is_not_counted_as_pass():
    cases = fixture()
    cases[0].remove(cases[0].find('skipped'))
    passed, exclusions = policy.verify_cases(cases, windows=True)
    assert passed == 417 and len(exclusions) == 43


@pytest.mark.parametrize('direction', ('en-uk', 'uk-en'))
def test_observed_windows_device_name_reasons(direction):
    # Independently transcribed from the exact-head Windows CI report.
    allowed = policy.windows_exclusions()
    assert allowed[f'test_extra_file[model/CON.txt-{direction}]'] == 'Filesystem aliases this name.'
    assert allowed[fr'test_extra_file[model/LPT\xb9-{direction}]'] == 'Filesystem rejects this name.'
    cases = fixture()
    con = next(c for c in cases if c.get('name') == f'test_extra_file[model/CON.txt-{direction}]')
    con.find('skipped').set('message', 'Filesystem rejects this name.')
    with pytest.raises(ValueError, match='Unexpected installed-evidence exclusion'):
        policy.verify_cases(cases, windows=True)



@pytest.mark.parametrize('windows,body,extra,expected', [
    (True, 'def test_one(): pytest.skip("native")', [], 0),
    (False, 'def test_one(): pytest.skip("native")', [], 1),
    (True, '@pytest.mark.skip(reason="setup")\ndef test_one(): pass', [], 1),
    (True, '@pytest.fixture\ndef resource():\n    yield\n    pytest.skip("teardown")\ndef test_one(resource): pass', [], 1),
    (True, '@pytest.mark.xfail(reason="xfail")\ndef test_one(): assert False', [], 1),
    (True, '@pytest.mark.xfail(reason="xpass", strict=False)\ndef test_one(): pass', [], 1),
    (True, 'def test_one(): assert False', [], 1),
    (True, 'def test_one(): pass\ndef test_two(): pass', ['-k', 'test_one'], 1),
    (True, 'def test_one(): pass', [], 0),
])
def test_scoped_child_lifecycle(tmp_path, windows, body, extra, expected):
    import os
    import subprocess
    source = tmp_path / 'test_sample.py'
    source.write_text('import pytest\n' + body + '\n', encoding='utf-8')
    env = dict(os.environ)
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS'):
        env.pop(key, None)
    env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    # Isolate pytest discovery from concurrent CI report directories sharing TEMP.
    # Explicit config and root also prevent unrelated ancestor configuration/hooks.
    config = tmp_path / 'pytest.ini'
    config.write_text('[pytest]\n', encoding='utf-8')
    result = subprocess.run([
        sys.executable, '-c', policy.scoped_pytest_child(windows=windows),
        'offline', 'source', str(policy.ci_check.ROOT), '-o', 'addopts=',
        '-c', str(config), '--rootdir', str(tmp_path), '--confcutdir', str(tmp_path),
        '--basetemp', str(tmp_path / 'child-temp'), '-p', 'no:cacheprovider',
        '-q', *extra, '--', str(source),
    ], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == expected, result.stdout + result.stderr
    if extra == ['-k', 'test_one']:
        assert '1 deselected' in result.stdout, result.stdout + result.stderr
        assert '1 passed' in result.stdout, result.stdout + result.stderr
        assert 'FAIL: pytest reported' in result.stdout, result.stdout + result.stderr


def test_changed_shared_child_fails_closed(monkeypatch):
    monkeypatch.setattr(policy.ci_check, 'PYTEST_CHILD', 'pass')
    with pytest.raises(ValueError, match='Shared strict pytest child changed'):
        policy.scoped_pytest_child(windows=True)
