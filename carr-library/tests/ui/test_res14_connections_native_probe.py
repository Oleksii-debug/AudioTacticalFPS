"""Fail-closed synthetic boundaries of the opt-in actual Windows observer."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


def load_probe():
    path = Path(__file__).with_name('native_res14_connections_smoke.py')
    spec = importlib.util.spec_from_file_location('res14_native_probe_contract', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def probe():
    return load_probe()


def wire(probe, **changes):
    body = {'model': probe.MODEL, 'messages': [{'role': 'user', 'content': probe.TEXT}], 'stream': False}
    body.update(changes)
    return json.dumps(body).encode()


def test_peer_admits_only_the_reviewed_exact_task(probe):
    probe.validate_request('/v1/chat/completions', {'Content-Type': 'application/json'}, wire(probe))


@pytest.mark.parametrize('route', ['/chat/completions', '/v1/models', '/v1/chat/completions?key=synthetic'])
def test_peer_rejects_unreviewed_routes(probe, route):
    with pytest.raises(AssertionError, match='route'):
        probe.validate_request(route, {}, wire(probe))


@pytest.mark.parametrize('header', ['Authorization', 'authorization', 'X-API-Key', 'xi-api-key', 'X-Goog-Api-Key', 'Cookie'])
def test_peer_rejects_credential_headers(probe, header):
    with pytest.raises(AssertionError, match='credentials'):
        probe.validate_request('/v1/chat/completions', {header: 'synthetic'}, wire(probe))


@pytest.mark.parametrize('changes', [
    {'model': 'different'}, {'stream': True}, {'response_format': {'type': 'json_object'}},
    {'messages': [{'role': 'user', 'content': 'changed synthetic content'}]},
    {'messages': [{'role': 'system', 'content': 'unapproved context'},
                  {'role': 'user', 'content': 'Exact native provider input remains local.'}]},
])
def test_peer_rejects_unapproved_request_changes(probe, changes):
    with pytest.raises(AssertionError, match='task data'):
        probe.validate_request('/v1/chat/completions', {}, wire(probe, **changes))


def row(caption, identifier, **changes):
    return {'hwnd': 42, 'id': identifier, 'caption': caption, 'class': 'Button',
            'owned': True, 'visible': True, 'enabled': True, **changes}


@pytest.mark.parametrize('caption,identifier,yes', [
    ('&Yes', 0, True), ('&No', 0, False), ('Yes', 6, True), ('No', 7, False),
    ('&Так', 5103, True), ('&Ні', 5104, False),
])
def test_actual_native_consent_semantics_allow_observed_zero_ids(probe, caption, identifier, yes):
    assert probe.consent_button([row(caption, identifier)], affirmative=yes) == 42


@pytest.mark.parametrize('rows,yes', [
    ([row('&Yes', 7)], True), ([row('&No', 6)], False),
    ([row('&Yes', 0, owned=False)], True), ([row('&No', 0, visible=False)], False),
    ([row('&Yes', 0, enabled=False)], True), ([row('&No', 0, **{'class': 'Static'})], False),
    ([row('Anything', 6)], True), ([row('&Yes', 0), row('Yes', 6, hwnd=43)], True),
])
def test_native_consent_refuses_ambiguous_or_unowned_buttons(probe, rows, yes):
    with pytest.raises(AssertionError, match='ambiguous'):
        probe.consent_button(rows, affirmative=yes)


def test_export_proof_requires_same_profiles_and_no_credential_authority(probe, tmp_path):
    before = {'version': 1, 'profiles': [{'id': 'first', 'name': 'Synthetic', 'credential_ref': 'url-api-synthetic'}]}
    exported = tmp_path / 'export.json'
    exported.write_text(json.dumps({'version': 1, 'profiles': [
        {'id': 'first', 'name': 'Synthetic', 'credential_ref': None}]}))
    assert probe.verify_export(exported, before, 'secret-synthetic')['usable_credentials'] is False
    exported.write_text(json.dumps(before))
    with pytest.raises(AssertionError, match='credential authority'):
        probe.verify_export(exported, before, 'secret-synthetic')
    exported.write_text(json.dumps({'version': 1, 'profiles': []}))
    with pytest.raises(AssertionError, match='changed settings'):
        probe.verify_export(exported, before, 'secret-synthetic')


@pytest.mark.parametrize('address', [('example.org', 1234), ('127.0.0.1', 1235), ('::1', 1234, 0, 0)])
def test_native_process_audit_refuses_unowned_destinations(probe, address):
    # Do not bind a socket or install a process-wide audit hook in source tests.
    peer = object.__new__(probe.LocalPeer)
    peer.port, peer.connections = 1234, []
    with pytest.raises(AssertionError, match='unowned'):
        peer.audit('socket.connect', (None, address))
    assert peer.connections == [{'allowed': False}]


def test_native_process_audit_accepts_only_exact_numeric_loopback(probe):
    peer = object.__new__(probe.LocalPeer)
    peer.port, peer.connections = 1234, []
    peer.audit('socket.connect', (None, ('127.0.0.1', 1234)))
    peer.audit('socket.getaddrinfo', ('127.0.0.1', 1234, 0, 0, 0))
    assert peer.connections == [{'allowed': True}]
    with pytest.raises(AssertionError, match='name resolution'):
        peer.audit('socket.getaddrinfo', ('localhost', 1234, 0, 0, 0))


def retirement_fixture(fault=None, *, hwnd=12345):
    observed = {'closed': False, 'top': object(), 'skipped': 0,
                'hwnd_live': fault != 'initial_hwnd_missing'}
    frame = SimpleNamespace(_closing=False)
    frame.operation_progress = SimpleNamespace(closed=False,
        timer=SimpleNamespace(IsRunning=lambda: fault == 'timer_live' or not observed['closed']))

    def close():
        observed['closed'] = True
        frame._closing = True
        frame.operation_progress.closed = fault != 'progress_live'
        return fault != 'close_refused'

    frame.Close = close
    frame.GetHandle = lambda: hwnd
    native = SimpleNamespace(IsWindow=lambda observed_hwnd: observed_hwnd == hwnd and observed['hwnd_live'])
    frame.Bind = lambda kind, callback: observed.update(callback=callback)
    gui = SimpleNamespace(SetTopWindow=lambda window: observed.update(top=window),
        IsMainLoopRunning=lambda: fault != 'main_loop_exited',
        GetExitOnFrameDelete=lambda: fault == 'auto_exit_enabled')
    wx = SimpleNamespace(EVT_WINDOW_DESTROY=object())

    def event(owner):
        return SimpleNamespace(GetEventObject=lambda: owner,
            Skip=lambda: observed.update(skipped=observed['skipped'] + 1))

    return wx, gui, frame, native, observed, event


def test_retirement_requires_exact_destroy_after_production_close(probe):
    wx, gui, frame, native, observed, event = retirement_fixture()
    driver = probe.retire_desktop(wx, gui, frame, native)
    predicate, label, timeout = next(driver)
    assert observed['closed'] and observed['top'] is None
    assert timeout == 20 and 'native retirement' in label
    assert not predicate()
    observed['callback'](event(object()))
    assert not predicate()  # A child window does not retire the desktop.
    observed['callback'](event(frame))
    assert not predicate()  # Even an exact wx notification cannot prove OS destruction.
    observed['hwnd_live'] = False
    assert predicate() and observed['skipped'] == 2
    with pytest.raises(StopIteration) as finished:
        next(driver)
    assert finished.value.value == {'source_destroyed': True, 'progress_closed': True,
        'progress_timer_stopped': True, 'main_loop_running': True,
        'exit_on_frame_delete': False, 'initiation': 'production_close_handler',
        'source_hwnd': 12345, 'wx_destroy_identity_observed': True}


def test_retirement_admits_native_destruction_without_same_python_wrapper(probe):
    wx, gui, frame, native, observed, event = retirement_fixture()
    driver = probe.retire_desktop(wx, gui, frame, native)
    predicate, _, _ = next(driver)
    observed['callback'](event(object()))
    assert not predicate()
    observed['hwnd_live'] = False
    assert predicate()
    with pytest.raises(StopIteration) as finished:
        next(driver)
    assert finished.value.value['source_destroyed'] is True
    assert finished.value.value['wx_destroy_identity_observed'] is False


def test_restored_frame_requires_its_own_native_retirement(probe):
    source = retirement_fixture(hwnd=12345)
    restored = retirement_fixture(hwnd=67890)
    original = probe.retire_desktop(*source[:4])
    source_retired, _, _ = next(original)
    source[4]['hwnd_live'] = False
    assert source_retired()
    with pytest.raises(StopIteration):
        next(original)
    final = probe.retire_desktop(*restored[:4])
    restored_retired, _, _ = next(final)
    assert source_retired() and not restored_retired()
    restored[4]['callback'](restored[5](restored[2]))
    assert not restored_retired()  # A wx callback alone is still insufficient.
    restored[4]['hwnd_live'] = False
    assert restored_retired()
    with pytest.raises(StopIteration) as finished:
        next(final)
    assert finished.value.value['source_hwnd'] == 67890
    assert finished.value.value['source_destroyed'] is True


@pytest.mark.parametrize('fault', ['close_refused', 'progress_live', 'timer_live',
                                  'main_loop_exited', 'auto_exit_enabled', 'hwnd_still_live',
                                  'initial_hwnd_missing'])
def test_retirement_refuses_incomplete_native_lifetime(probe, fault):
    wx, gui, frame, native, observed, event = retirement_fixture(fault)
    driver = probe.retire_desktop(wx, gui, frame, native)
    with pytest.raises(AssertionError):
        next(driver)
        observed['callback'](event(frame))
        if fault != 'hwnd_still_live':
            observed['hwnd_live'] = False
        next(driver)


def test_added_stages_preserve_the_exact_original_remaining_budget(probe):
    now = [1000.0]
    budget = probe.JourneyBudget(lambda: now[0])
    now[0] += 42
    budget.begin('preferences')
    assert budget.remaining == 123
    now[0] += 164
    result = budget.finish('preferences')
    assert result == {'seconds': 164, 'limit_seconds': 165, 'original_remaining_seconds': 123}
    assert budget.original_remaining() == 123
    now[0] += 3
    budget.begin('merge')
    now[0] += 165
    assert budget.finish('merge')['original_remaining_seconds'] == 120
    now[0] += 10
    assert budget.original_remaining() == 110


@pytest.mark.parametrize('fault', ['overrun', 'backwards', 'wrong_stage', 'overlap',
                                  'duplicate', 'unknown', 'original_expired'])
def test_stage_budget_refuses_incomplete_or_extended_lifetime(probe, fault):
    now = [1000.0]
    budget = probe.JourneyBudget(lambda: now[0])
    with pytest.raises(AssertionError):
        if fault == 'original_expired':
            now[0] += 165
            budget.begin('preferences')
        elif fault == 'unknown':
            budget.begin('undeclared')
        else:
            budget.begin('preferences')
            if fault == 'overrun':
                now[0] += 165.001
            elif fault == 'backwards':
                now[0] -= 0.001
            elif fault == 'overlap':
                budget.begin('merge')
            budget.finish('merge' if fault == 'wrong_stage' else 'preferences')
            if fault == 'duplicate':
                budget.begin('preferences')


def test_failure_unwinds_active_child_before_disabled_parent_and_keeps_outer_exit(probe):
    calls, scheduled, errors = [], [], []

    class Dialog:
        def __init__(self, name, enabled):
            self.name, self.enabled, self.live = name, enabled, True

        def IsModal(self):
            return self.live

        def IsShown(self):
            return self.live

        def IsEnabled(self):
            return self.enabled

        def EndModal(self, value):
            assert self.enabled, 'Ending a suspended parent modal loop is invalid.'
            assert value == 5101
            calls.append(self.name)
            self.live = False

    parent, child = Dialog('settings', False), Dialog('allowed accounts', True)
    wx = SimpleNamespace(Dialog=Dialog, ID_CANCEL=5101,
        GetTopLevelWindows=lambda: [parent, child])
    loop = SimpleNamespace(ScheduleExit=lambda code: calls.append(('outer', code)))
    gui = SimpleNamespace(IsMainLoopRunning=lambda: True, GetMainLoop=lambda: loop)
    probe.unwind_failed_dialogs(wx, gui, escape=lambda: calls.append('escape'),
        schedule=scheduled.append, record_error=errors.append)
    assert calls == [('outer', 1), 'allowed accounts'] and not errors
    assert parent.live and len(scheduled) == 1
    # The caller returns through the child ShowModal/finally before the next
    # scheduled callback observes an enabled parent, exactly as wx requires.
    parent.enabled = True
    scheduled.pop(0)()
    assert calls == [('outer', 1), 'allowed accounts', ('outer', 1), 'settings']
    assert not parent.live and not errors and len(scheduled) == 1
    gui.IsMainLoopRunning = lambda: False
    scheduled.pop(0)()
    assert not scheduled and calls[-1] == 'settings'


def test_native_cleanup_error_does_not_skip_outer_failure_exit_or_next_unwind(probe):
    calls, scheduled, errors = [], [], []
    wx = SimpleNamespace(Dialog=type('Dialog', (), {}), ID_CANCEL=5101,
        GetTopLevelWindows=lambda: [])
    gui = SimpleNamespace(IsMainLoopRunning=lambda: True,
        GetMainLoop=lambda: SimpleNamespace(ScheduleExit=lambda code: calls.append(code)))

    def broken_common_dialog_escape():
        raise RuntimeError('owned common dialog refused cleanup')

    probe.unwind_failed_dialogs(wx, gui, escape=broken_common_dialog_escape,
        schedule=scheduled.append, record_error=errors.append)
    assert calls == [1] and len(scheduled) == 1
    assert len(errors) == 1 and 'owned common dialog refused cleanup' in errors[0]


def test_failure_refuses_observed_yes_no_dialog_once_without_escape(probe):
    from unittest.mock import Mock
    rows = [{'hwnd': 101, 'caption': 'No', 'id': 0, 'class': 'Button',
             'owned': True, 'visible': True, 'enabled': True}]
    observer = SimpleNamespace(reject_owned_confirmation=Mock(return_value={'method': 'owned No'}))
    native = SimpleNamespace(IsWindow=lambda hwnd: hwnd == 100)
    control_reader = Mock(return_value=rows)
    posted = {}
    options = dict(foreground=100, title=lambda hwnd: 'Exact task review',
                   controls=control_reader, process_id=42, posted=posted)
    observed = {'hwnd': 100, 'title': 'Exact task review'}
    assert probe.refuse_observed_confirmation(observer, native, observed, **options)
    assert probe.refuse_observed_confirmation(observer, native, observed, **options)
    observer.reject_owned_confirmation.assert_called_once_with(native, 100, rows, process_id=42)
    control_reader.assert_called_once_with('Exact task review')
    assert posted == {100: {'method': 'owned No'}}


@pytest.mark.parametrize('fault', ['missing', 'different-window', 'different-title', 'destroyed'])
def test_failure_cannot_borrow_a_previous_native_confirmation(probe, fault):
    from unittest.mock import Mock
    observer = SimpleNamespace(reject_owned_confirmation=Mock())
    observed = None if fault == 'missing' else {'hwnd': 100, 'title': 'Exact task review'}
    native = SimpleNamespace(IsWindow=lambda hwnd: fault != 'destroyed')
    controls = Mock()
    assert not probe.refuse_observed_confirmation(observer, native, observed,
        foreground=200 if fault == 'different-window' else 100,
        title=lambda hwnd: 'Another dialog' if fault == 'different-title' else 'Exact task review',
        controls=controls, process_id=42, posted={})
    observer.reject_owned_confirmation.assert_not_called()
    controls.assert_not_called()


def test_optional_catalog_cannot_expand_the_aggregate_native_budget(probe, monkeypatch, tmp_path):
    output = tmp_path / 'not-created'
    monkeypatch.setattr(probe.sys, 'argv', ['native-connections',
        '--nvda-receipt', str(tmp_path / 'not-opened.json'), '--source-commit', '0' * 40,
        '--language', 'en', '--output', str(output), '--journeys', *probe.JOURNEYS])
    with pytest.raises(AssertionError, match='660-second'):
        probe.main()
    assert not output.exists(), 'An over-budget selection must fail before any native resource is created.'
