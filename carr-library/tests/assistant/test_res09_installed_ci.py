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
