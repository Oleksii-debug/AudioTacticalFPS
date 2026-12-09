"""Bounded receiver contracts using the actual UIA reader with COM boundary doubles.

These checks exercise fallback and error handling; they do not observe Windows
providers or qualify NVDA. The native probes provide that separate API evidence.
"""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.ui import probe_catalog_quality_providers as provider


TEXT = 'IUIAutomationTextPattern.DocumentRange.GetText'
VALUE = 'IUIAutomationValuePattern.CurrentValue'
LEGACY = 'IUIAutomationLegacyIAccessiblePattern.CurrentValue'
METHODS = (TEXT, VALUE, LEGACY)
PATTERNS = (10014, 10002, 10018)


class NativeError(Exception):
    def __init__(self, hresult):
        super().__init__('Synthetic native API failure')
        self.hresult = hresult


class Pattern:
    def __init__(self, interface, value):
        self.interface, self.value = interface, value
        self.text_limits = []

    def QueryInterface(self, interface):
        assert interface is self.interface
        return self

    def _read(self):
        if isinstance(self.value, Exception):
            raise self.value
        return self.value

    @property
    def DocumentRange(self):
        return self

    def GetText(self, limit):
        self.text_limits.append(limit)
        return self._read()

    @property
    def CurrentValue(self):
        return self._read()


class Element:
    def __init__(self, patterns):
        self.patterns, self.calls = patterns, []

    def GetCurrentPattern(self, identity):
        self.calls.append(identity)
        result = self.patterns[identity]
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture(scope='module')
def actual_reader():
    # Extract the shipped nested reader without initializing Windows COM.
    # Its algorithm and observe_value implementation are never copied here.
    source = Path(provider.__file__)
    tree = ast.parse(source.read_text(encoding='utf-8'))
    client = next(node for node in tree.body
                  if isinstance(node, ast.FunctionDef) and node.name == 'client')
    reader = next(node for node in client.body
                  if isinstance(node, ast.FunctionDef) and node.name == 'uia_value')
    interfaces = {identity: object() for identity in PATTERNS}
    namespace = {
        'uia_library': SimpleNamespace(
            IUIAutomationTextPattern=interfaces[10014],
            IUIAutomationValuePattern=interfaces[10002],
            IUIAutomationLegacyIAccessiblePattern=interfaces[10018]),
        'observe_value': provider.observe_value,
        'MAX_VALUE_UNITS': provider.MAX_VALUE_UNITS,
    }
    exec(compile(ast.Module(body=[reader], type_ignores=[]), str(source), 'exec'), namespace)
    return SimpleNamespace(read=namespace['uia_value'], interfaces=interfaces)


@pytest.mark.parametrize('index,text', [
    (0, 'Опис & {literal}\r\nSecond line'),
    (1, 'Опис & {literal}\r\nSecond line'),
    (2, 'Опис & {literal}\r\nSecond line'),
    (0, ''),
])
def test_multiline_stops_at_first_observed_native_value(actual_reader, index, text):
    pattern = Pattern(actual_reader.interfaces[PATTERNS[index]], text)
    element = Element({**{identity: None for identity in PATTERNS[:index]},
                       PATTERNS[index]: pattern})
    result = actual_reader.read(element, 'multiline')
    assert element.calls == list(PATTERNS[:index + 1])
    assert result['result'] == 'OBSERVED' and result['complete'] is True
    assert result['value'] == text and result['method'] == METHODS[index]
    attempts = result['attempts']
    assert [row['method'] for row in attempts] == list(METHODS[:index + 1])
    assert all(row['result'] == 'UNAVAILABLE' for row in attempts[:-1])
    assert attempts[-1] == {key: value for key, value in result.items() if key != 'attempts'}
    if index == 0:
        assert pattern.text_limits == [provider.MAX_VALUE_UNITS + 1]
    else:
        assert pattern.text_limits == []


def test_all_unavailable_patterns_never_manufacture_a_value(actual_reader):
    element = Element(dict.fromkeys(PATTERNS))
    result = actual_reader.read(element, 'multiline')
    assert element.calls == list(PATTERNS)
    assert result['result'] == 'UNAVAILABLE'
    assert result['method'] == LEGACY
    assert 'value' not in result and 'complete' not in result
    assert [row['method'] for row in result['attempts']] == list(METHODS)
    assert all(row['result'] == 'UNAVAILABLE' for row in result['attempts'])


@pytest.mark.parametrize('index', [0, 1])
def test_native_errors_stop_fallback_even_after_an_unavailable_pattern(actual_reader, index):
    pattern = Pattern(actual_reader.interfaces[PATTERNS[index]], NativeError(-2147467259))
    element = Element({**{identity: None for identity in PATTERNS[:index]},
                       PATTERNS[index]: pattern})
    result = actual_reader.read(element, 'multiline')
    assert element.calls == list(PATTERNS[:index + 1])
    assert result['result'] == 'ERROR' and result['hresult'] == '0x80004005'
    assert result['method'] == METHODS[index]
    assert result['attempts'][-1]['result'] == 'ERROR'
    assert 'value' not in result and 'complete' not in result


@pytest.mark.parametrize('index', [0, 1])
def test_over_limit_values_stop_fallback_without_claiming_complete_text(actual_reader, index):
    # The actual observe_value guard rejects UTF-16 overflow, even when the
    # number of Python characters is below the limit.
    text = '😀' * (provider.MAX_VALUE_UNITS // 2 + 1)
    pattern = Pattern(actual_reader.interfaces[PATTERNS[index]], text)
    element = Element({**{identity: None for identity in PATTERNS[:index]},
                       PATTERNS[index]: pattern})
    result = actual_reader.read(element, 'multiline')
    assert element.calls == list(PATTERNS[:index + 1])
    assert result['result'] == 'ERROR' and result['method'] == METHODS[index]
    assert result['utf16_units'] > result['limit'] == provider.MAX_VALUE_UNITS
    assert result['attempts'][-1]['result'] == 'ERROR'
    assert 'value' not in result and result.get('complete') is not True
    if index == 0:
        assert pattern.text_limits == [provider.MAX_VALUE_UNITS + 1]


def test_singleline_value_route_preserves_the_existing_response_contract(actual_reader):
    pattern = Pattern(actual_reader.interfaces[10002], 'Railway')
    element = Element({10002: pattern})
    result = actual_reader.read(element, 'value')
    assert element.calls == [10002]
    assert result == {
        'result': 'OBSERVED', 'method': VALUE, 'value': 'Railway',
        'complete': True, 'utf16_units': 7, 'limit': provider.MAX_VALUE_UNITS,
    }
    assert pattern.text_limits == []


def test_unsupported_api_is_retained_before_trying_the_next_real_interface(actual_reader):
    value = Pattern(actual_reader.interfaces[10002], 'Source metadata')
    element = Element({10014: NativeError(-2147467263), 10002: value})
    result = actual_reader.read(element, 'multiline')
    assert element.calls == [10014, 10002]
    assert result['result'] == 'OBSERVED' and result['value'] == 'Source metadata'
    unavailable = result['attempts'][0]
    assert unavailable['result'] == 'UNAVAILABLE'
    assert unavailable['method'] == TEXT and unavailable['hresult'] == '0x80004001'
    assert result['attempts'][1]['method'] == VALUE
