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



@pytest.fixture
def native_name_resets():
    """Execute the shipped phase/row validators without importing wx/COM."""
    from tests.ui.probe_literature_matrix_providers import ROLES

    path = Path(__file__).with_name('native_res11_exact_edition_smoke.py')
    tree = ast.parse(path.read_text(encoding='utf-8'))
    probe = next(node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name == 'run_probe')
    wanted = ('checked', 'observe_controls', 'observe_query_reset', 'providers_complete')
    functions = [node for node in probe.body
                 if isinstance(node, ast.FunctionDef) and node.name in wanted]
    assert len(functions) == len(wanted)

    class Query:
        def __init__(self, handle):
            self.handle = handle

        def GetHandle(self):
            return self.handle

        def GetName(self):
            raise AssertionError('The native expectation must not come from wx Name')

        def GetValue(self):
            raise AssertionError('The native expectation must not come from wx Value')

    query = Query(73)
    state = SimpleNamespace(query=query, focus=query, actual_name='Search words or phrase',
        actual_value='Railway', corrupt=None, watchdog=False, calls=[])
    selected_rows = [dict(control='selected-original-observation')]
    observation = dict(status='PASS', rows=selected_rows, targets=[], followups=[])
    errors = []

    def observe(gui, targets, remaining):
        assert len(targets) == 1 and 0 < remaining <= 15
        state.calls.append(targets[0].copy())
        row = dict(control='query', hwnd=state.focus.GetHandle(),
            uia=dict(result='OBSERVED', name=state.actual_name, role=ROLES['text'][0],
                     enabled=True, focusable=True, has_focus=True,
                     value_observation=dict(result='OBSERVED', complete=True,
                         method=VALUE, value=state.actual_value)),
            msaa=dict(result='OBSERVED', name=state.actual_name, role=ROLES['text'][1],
                      state=0x100004,
                      value_observation=dict(result='OBSERVED', complete=True,
                          method='IAccessible.accValue(CHILDID_SELF)', value=state.actual_value)))
        if state.corrupt is not None:
            layer, field = state.corrupt
            if field == 'name':
                row[layer]['name'] = 'Search words or phrase in selected edition: Prameň & AT&T'
            else:
                row[layer]['value_observation']['value'] = 'stale query'
        if state.watchdog:
            errors.append('Native observation deadline expired')
        return [row]

    namespace = dict(
        checks=[], failures=errors, provider=observation, observe=observe,
        gui=object(), probe_deadline=100.0, time=SimpleNamespace(monotonic=lambda: 1.0),
        wx=SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda: state.focus)),
        language='en', ROLES=ROLES,
    )
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), 'exec'), namespace)
    state.namespace = namespace
    state.observation = observation
    state.Query = Query
    return state


@pytest.mark.parametrize('language,name', [
    ('en', 'Search words or phrase'), ('uk', 'Пошукові слова або фраза')])
def test_native_reset_phases_use_fresh_rows_and_independent_literal_expectations(
        native_name_resets, language, name):
    state = native_name_resets
    namespace = state.namespace
    namespace['language'] = language
    state.actual_name = name
    selected = state.observation['rows']
    assert not namespace['providers_complete']()
    assert namespace['observe_query_reset'](state.query, 'clear')
    assert not namespace['providers_complete']()
    replacement = state.Query(74)
    state.focus, state.actual_value = replacement, ''
    assert namespace['observe_query_reset'](replacement, 'workspace')
    assert namespace['providers_complete']()
    assert state.observation['rows'] is selected
    assert [row['phase'] for row in state.observation['followups']] == ['clear', 'workspace']
    assert [row['status'] for row in state.observation['followups']] == ['PASS', 'PASS']
    assert [(target['hwnd'], target['expected_name'], target['expected_value'])
            for target in state.calls] == [(73, name, 'Railway'), (74, name, '')]


@pytest.mark.parametrize('phase,layer,field', [
    ('clear', 'uia', 'name'), ('clear', 'msaa', 'value'),
    ('workspace', 'uia', 'value'), ('workspace', 'msaa', 'name')])
def test_stale_native_name_or_value_after_scope_change_cannot_be_a_pass(
        native_name_resets, phase, layer, field):
    state = native_name_resets
    namespace = state.namespace
    query = state.query
    if phase == 'workspace':
        assert namespace['observe_query_reset'](query, 'clear')
        query = state.Query(74)
        state.focus, state.actual_value = query, ''
    state.corrupt = (layer, field)
    with pytest.raises(AssertionError):
        namespace['observe_query_reset'](query, phase)
    assert state.observation['status'] == 'PASS'  # The earlier selected observation stays intact.
    failed = state.observation['followups'][-1]
    assert failed['phase'] == phase and failed['status'] == 'FAIL'
    assert failed['rows'] and not namespace['providers_complete']()


def test_selected_observation_alone_or_missing_reordered_failed_resets_are_incomplete(native_name_resets):
    state = native_name_resets
    complete = state.namespace['providers_complete']
    for phases in ((), ('clear',), ('workspace',), ('workspace', 'clear'),
                   ('clear', 'clear'), ('clear', 'workspace', 'workspace')):
        state.observation['followups'] = [dict(phase=phase, status='PASS') for phase in phases]
        assert not complete()
    state.observation['followups'] = [dict(phase='clear', status='PASS'),
                                     dict(phase='workspace', status='FAIL')]
    assert not complete()
    state.observation['followups'][-1]['status'] = 'PASS'
    assert complete()
    state.observation['status'] = 'FAIL'
    assert not complete()


def test_reset_watchdog_failure_retains_rows_without_resuming_or_claiming_completion(native_name_resets):
    state = native_name_resets
    state.watchdog = True
    assert state.namespace['observe_query_reset'](state.query, 'clear') is False
    record = state.observation['followups'][0]
    assert record['status'] == 'FAIL' and record['rows']
    assert state.namespace['failures'] == ['Native observation deadline expired']
    assert not state.namespace['providers_complete']()
