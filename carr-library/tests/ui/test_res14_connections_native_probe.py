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


@pytest.fixture
def completed_reader(probe):
    # Exercise the actual admitted key-edge reader; only the native window and
    # input boundary are doubles in this portable source contract.
    path = Path(__file__).parents[2] / 'scripts/windows_nvda_reader_smoke.py'
    spec = importlib.util.spec_from_file_location('completed_result_owned_reader', path)
    support = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(support)
    state = SimpleNamespace(value='Running approved provider task…', focus=None,
        foreground=77, pid=probe.os.getpid(), caret=9, events=[], boundary=0)
    class Control:
        def GetValue(self): return state.value
        def GetHandle(self): return 41
        def IsEditable(self): return False
        def GetInsertionPoint(self): return state.caret
        def SetValue(self, value): raise AssertionError('The observer must not rewrite status.')
        def SetFocus(self): raise AssertionError('The observer must not programmatically move focus.')
    control = Control()
    state.focus = control
    owner = SimpleNamespace(GetHandle=lambda: 77)
    wx = SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda: state.focus),
        TextCtrl=Control, GetTopLevelParent=lambda value: owner,
        WXK_CONTROL=1, WXK_HOME=2, WXK_INSERT=3, WXK_DOWN=4)
    def key_up(key):
        if key == wx.WXK_HOME:
            state.caret = 0
        return True
    def require(condition, message):
        if not condition:
            raise AssertionError(message)
    def wait(predicate, label, timeout):
        yield predicate, label, timeout
    def mark(label):
        state.boundary = len(state.events)
    o = SimpleNamespace(require=require, wait=wait, mark=mark,
        native=SimpleNamespace(GetForegroundWindow=lambda: state.foreground),
        support=SimpleNamespace(window_pid=lambda native, hwnd: state.pid),
        research=SimpleNamespace(NativeReadAll=support.NativeReadAll),
        simulator=SimpleNamespace(KeyDown=lambda key: True, KeyUp=key_up),
        actions=[], nvda_pid=912,
        speech_rows=lambda label: state.events[state.boundary:])
    context = SimpleNamespace(o=o, wx=wx, state={}, report={})
    expected = 'Provider output saved: exact.txt. Recorded cost is an estimate; actual billing was not supplied by the provider.'
    def event(**changes):
        return dict(kind='synth_speech', synth='espeak', pid=912, text=expected,
            focus=dict(process_id=probe.os.getpid(), window_handle=41), **changes)
    def start(value=expected):
        state.value = value
        driver = probe.read_completed_result(context, control, expected, 'result', ['Provider output saved'])
        predicate, label, timeout = next(driver)
        assert timeout == 12 and label == 'actual NVDA completed result read: result'
        return driver, predicate
    return SimpleNamespace(state=state, control=control, o=o, context=context,
        expected=expected, event=event, start=start)


def test_completed_status_reads_real_owned_key_sequence_and_requires_fresh_actual_speech(completed_reader):
    f = completed_reader
    f.state.events.append(f.event())
    driver, predicate = f.start()
    for _ in range(12):
        assert not predicate()  # A pre-existing matching utterance cannot pass.
    assert f.o.actions and f.state.caret == 0
    assert [(row['event'], row['key']) for row in f.o.actions] == [
        ('key_down', 1), ('key_down', 2), ('key_up', 2), ('key_up', 1),
        ('key_down', 3), ('key_down', 4), ('key_up', 4), ('key_up', 3)]
    fresh = f.event()
    f.state.events.append(fresh)
    assert predicate()
    with pytest.raises(StopIteration): next(driver)
    proof, = f.context.report['speech_assertions']
    assert proof['events'] == [fresh] and proof['control_value'] == f.expected
    assert proof['native_read_all'] is True and proof['control_hwnd'] == 41
    assert proof['control_sha256'] == __import__('hashlib').sha256(f.expected.encode()).hexdigest()
    assert not f.context.state


@pytest.mark.parametrize('value', ['Running approved provider task…', 'Provider output saved: wrong.txt.', ''])
def test_completed_status_waits_for_exact_full_value_before_any_key_or_speech_mark(completed_reader, value):
    f = completed_reader
    driver, predicate = f.start(value)
    for _ in range(3): assert not predicate()
    assert not f.o.actions and f.state.boundary == 0 and not f.context.state
    driver.close()


@pytest.mark.parametrize('fault', ['generated', 'foreign_nvda', 'foreign_app', 'foreign_control', 'other_synth', 'partial'])
def test_completed_status_refuses_unbound_or_partial_actual_speech(completed_reader, fault):
    f = completed_reader
    driver, predicate = f.start()
    for _ in range(12): assert not predicate()
    row = f.event()
    if fault == 'generated': row['kind'] = 'generated_speech'
    elif fault == 'foreign_nvda': row['pid'] += 1
    elif fault == 'foreign_app': row['focus']['process_id'] += 1
    elif fault == 'foreign_control': row['focus']['window_handle'] += 1
    elif fault == 'other_synth': row['synth'] = 'silence'
    else: row['text'] = 'Provider output'
    f.state.events.append(row)
    assert not predicate() and not f.context.report
    driver.close()
    assert not f.context.state


@pytest.mark.parametrize('field,value', [('foreground', 88), ('pid', -1)])
def test_completed_status_refuses_foreign_owner_before_any_native_key(completed_reader, field, value):
    f = completed_reader
    setattr(f.state, field, value)
    driver, predicate = f.start()
    with pytest.raises(AssertionError, match='owned foreground'): predicate()
    assert not f.o.actions
    driver.close()


def test_completed_status_does_not_move_foreign_focus(completed_reader):
    f = completed_reader
    f.state.focus = object()
    driver, predicate = f.start()
    assert not predicate() and not f.o.actions
    driver.close()


def test_completed_status_changed_during_read_releases_only_owned_keys(completed_reader):
    f = completed_reader
    driver, predicate = f.start()
    assert not predicate()
    f.state.value = 'Changed after the read began.'
    with pytest.raises(RuntimeError, match='immutable control'): predicate()
    driver.close()
    assert [(row['event'], row['key'], row['cleanup']) for row in f.o.actions] == [
        ('key_down', 1, False), ('key_up', 1, True)]
    assert not f.context.report and not f.context.state


def test_completed_status_cancelled_read_releases_owned_modifier(completed_reader):
    f = completed_reader
    driver, predicate = f.start()
    assert not predicate()
    driver.close()
    assert [(row['event'], row['key'], row['cleanup']) for row in f.o.actions] == [
        ('key_down', 1, False), ('key_up', 1, True)]
    assert not f.context.report and not f.context.state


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


def failure_handler(probe, tmp_path, fault):
    """Execute the actual nested failure boundary with controlled wx errors."""
    import ast
    import os
    from copy import deepcopy
    source = Path(probe.__file__).read_text(encoding='utf-8')
    tree = ast.parse(source)
    main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'main')
    fail = next(node for node in main.body if isinstance(node, ast.Try))
    fail = next(node for node in fail.body if isinstance(node, ast.FunctionDef) and node.name == 'fail')
    phases, guards = [], []

    def observe(name):
        phases.append(name)
        if fault == name:
            raise RuntimeError('Synthetic retirement failure: ' + name)

    class Guard:
        def __init__(self, seconds, callback, args=()):
            self.seconds, self.callback, self.args = seconds, callback, args
            self.daemon = False
            guards.append(self)
        def start(self):
            observe('watchdog_started')

    class Dialog:
        def IsModal(self):
            return True
        def EndModal(self, value):
            observe('end_modal')

    def foreground():
        observe('foreground')
        return 17

    def main_loop():
        observe('get_main_loop')
        return SimpleNamespace(ScheduleExit=lambda: observe('schedule_exit'))

    state = {'reader': SimpleNamespace(close=lambda **kwargs: observe('reader_closed'))}
    report = {'status': 'FAIL', 'failures': []}
    timers = [SimpleNamespace(Stop=lambda: observe('timer_stopped'))]
    namespace = dict(vars(probe), Timer=Guard)
    factory = ast.parse('''
def factory(state, report, timers, native, support, simulator, wx, gui, output):
    failure_guard = None
    return fail
''').body[0]
    factory.body.insert(1, deepcopy(fail))
    exec(compile(ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[])),
                 str(probe.__file__), 'exec'), namespace)
    handler = namespace['factory'](state, report, timers,
        SimpleNamespace(GetForegroundWindow=foreground),
        SimpleNamespace(window_pid=lambda *args: os.getpid()),
        SimpleNamespace(Char=lambda *args: observe('escape')),
        SimpleNamespace(Dialog=Dialog, GetTopLevelWindows=lambda: [Dialog()], WXK_ESCAPE=27, ID_CANCEL=2),
        SimpleNamespace(GetMainLoop=main_loop), tmp_path)
    return handler, report, phases, guards


@pytest.mark.parametrize('fault', ['end_modal', 'reader_closed', 'timer_stopped',
                                  'foreground', 'escape', 'schedule_exit', 'get_main_loop'])
def test_native_failure_keeps_independent_nonzero_retirement_when_cleanup_raises(probe, tmp_path, fault):
    fail, report, phases, guards = failure_handler(probe, tmp_path, fault)
    fail('Original acceptance failure')
    assert len(guards) == 1 and guards[0].seconds == 5.0 and guards[0].daemon is True
    assert phases[0] == 'watchdog_started'
    assert 'get_main_loop' in phases
    if fault != 'get_main_loop':
        assert 'schedule_exit' in phases
    assert report['status'] == 'FAIL' and report['failures'][0] == 'Original acceptance failure'
    assert any('Synthetic retirement failure' in item for item in report['failures'][1:])
    fail('Repeated cleanup failure')
    assert len(guards) == 1


@pytest.mark.parametrize('write_fails', [False, True])
def test_hard_failure_retirement_cannot_be_prevented_by_receipt_failure(probe, tmp_path, monkeypatch, write_fails):
    exits = []
    monkeypatch.setattr(probe.os, '_exit', exits.append)
    report = {'status': 'PASS', 'failures': ['Original acceptance failure']}
    if write_fails:
        def broken_write(*args, **kwargs):
            raise OSError('Synthetic receipt failure')
        monkeypatch.setattr(Path, 'write_text', broken_write)
        with pytest.raises(OSError, match='Synthetic receipt failure'):
            probe.failed_retirement_exit(report, tmp_path)
    else:
        probe.failed_retirement_exit(report, tmp_path)
        saved = json.loads((tmp_path / 'result.json').read_text(encoding='utf-8'))
        assert saved['status'] == 'FAIL' and saved['failures'][0] == 'Original acceptance failure'
    assert exits == [1] and report['status'] == 'FAIL'


def test_unavailable_failure_watchdog_exits_nonzero_immediately(probe, tmp_path, monkeypatch):
    exits = []
    monkeypatch.setattr(probe.os, '_exit', exits.append)
    fail, report, phases, guards = failure_handler(probe, tmp_path, 'watchdog_started')
    fail('Original acceptance failure')
    assert exits == [1] and phases == ['watchdog_started']
    assert report['status'] == 'FAIL' and report['failures'][0] == 'Original acceptance failure'


def test_failed_retirement_exit_survives_broken_console(probe, tmp_path, monkeypatch):
    exits = []
    monkeypatch.setattr(probe.os, '_exit', exits.append)
    def broken_console(*args, **kwargs):
        raise OSError('Synthetic console failure')
    monkeypatch.setattr(probe, 'print', broken_console, raising=False)
    report = {'status': 'PASS', 'failures': ['Original acceptance failure']}
    with pytest.raises(OSError, match='Synthetic console failure'):
        probe.failed_retirement_exit(report, tmp_path)
    assert exits == [1] and report['status'] == 'FAIL'
    assert json.loads((tmp_path / 'result.json').read_text())['status'] == 'FAIL'
