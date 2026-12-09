"""Source-only refusal contracts for the terminal native journey gate.

Synthetic dictionaries exercise receipt validation, never claim Windows,
keyboard, NVDA or provider acceptance. The workflow also requires both actual
native processes, exact source, transcript and non-silent bound WASAPI bytes.
"""
from copy import deepcopy
import ast
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

PATH = Path(__file__).with_name('native_provider_jobs_smoke.py')
SPEC = importlib.util.spec_from_file_location('provider_jobs_probe_contract', PATH)
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)
HARNESS = PROBE.load('provider_jobs_native_speech_contract',
                    PATH.with_name('native_api_connections_smoke.py'))


def host_callback(name, namespace):
    """Execute the actual callback against a deterministic native facade."""
    tree = ast.parse(Path(HARNESS.__file__).read_text(encoding='utf-8'))
    node, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name]
    node = deepcopy(node)
    node.body = [statement for statement in node.body if not isinstance(statement, ast.Nonlocal)]
    exec(compile(ast.Module(body=[node], type_ignores=[]), HARNESS.__file__, 'exec'), namespace)
    return namespace[name]


@pytest.fixture
def native_confirmation():
    v = SimpleNamespace(hwnd=100, title='Approve the complete provider plan',
        foreground=100, owned=True, focused=102, live={100, 101, 102},
        process=42, thread=7, actions=[], scheduled=[])
    v.yes = dict(hwnd=101, caption='&Yes', id=0, owned=True, visible=False,
                 enabled=True, **{'class': 'Button'})
    v.no = {**v.yes, 'hwnd': 102, 'caption': '&No'}
    v.rows = [v.yes, v.no]
    v.observation = {'title': v.title, 'hwnd': None, 'buttons': []}

    def owner(hwnd, pointer):
        pointer._obj.value = v.process if hwnd in v.live else 0
        return v.thread if hwnd in v.live else 0

    v.native = SimpleNamespace(
        GetForegroundWindow=lambda: v.foreground,
        GetWindowThreadProcessId=owner, IsWindow=lambda hwnd: hwnd in v.live,
        IsChild=lambda parent, child: parent == 100 and child in (101, 102),
        IsWindowVisible=lambda hwnd: next(row['visible'] for row in v.rows if row['hwnd'] == hwnd),
        IsWindowEnabled=lambda hwnd: next(row['enabled'] for row in v.rows if row['hwnd'] == hwnd),
        GetDlgCtrlID=lambda hwnd: next(row['id'] for row in v.rows if row['hwnd'] == hwnd),
        PostMessageW=Mock(return_value=1))
    v.controls = lambda hwnd: v.rows if hwnd == v.hwnd else []
    v.ready = lambda: HARNESS.ready_confirmation(v.observation, title=v.observation['title'],
        foreground=v.native.GetForegroundWindow, window_title=lambda: v.title,
        owned=lambda: v.owned, controls=v.controls, focus=lambda: v.focused)
    return v


@pytest.mark.parametrize('language', ('en', 'uk'))
def test_confirmation_waits_for_visible_buttons_and_default_no_in_one_original_bound(native_confirmation, language):
    v = native_confirmation
    if language == 'uk':
        v.yes['caption'], v.no['caption'] = '&Так', '&Ні'
    state, report = {}, {'checks': []}

    def wait(predicate, label, timeout=12):
        yield predicate, label, timeout

    def check(label, accepted):
        assert accepted, label
        report['checks'].append(label)

    def press(key):
        v.actions.append(key)
        v.focused = v.yes['hwnd']

    callback = host_callback('confirmation', dict(
        tr=lambda value: value, wait=wait, state=state, report=report,
        ready_confirmation=HARNESS.ready_confirmation, user32=v.native,
        native_title=lambda: v.title, owns_foreground=lambda: v.owned,
        native_confirmation_controls=v.controls, native_focus=lambda: v.focused,
        native_confirmation_button=HARNESS.native_confirmation_button,
        check=check, fixture=SimpleNamespace(rows=[]), mark=lambda: 0,
        press=press, wx=SimpleNamespace(WXK_TAB=9)))
    route = callback(v.title, False)
    predicate, label, timeout = next(route)
    assert timeout == 12 and 'Actual native confirmation' in label
    assert not predicate(), 'The real 1ac hidden-button snapshot must remain pending.'
    assert not v.actions and not report['checks']
    v.yes['visible'] = v.no['visible'] = True
    v.focused = v.yes['hwnd']
    assert not predicate(), 'A ready pair with default Yes is not admitted.'
    assert not v.actions
    v.focused = v.no['hwnd']
    assert predicate()
    _, next_label, next_timeout = next(route)
    assert next_label == 'Keyboard moves from default No to Yes' and next_timeout == 12
    assert v.actions == [9]
    assert 'Native confirmation defaults to No' in report['checks']
    assert state['native_confirmation']['hwnd'] == v.hwnd
    route.close()


@pytest.mark.parametrize('fault', ('yes_id', 'no_id', 'unowned', 'disabled', 'class',
                                  'ambiguous', 'aliased', 'foreign_dialog', 'changed_hwnd', 'changed_title'))
def test_readiness_does_not_wait_away_untrusted_or_changed_identity(native_confirmation, fault):
    v = native_confirmation
    assert not v.ready()
    v.yes['visible'] = v.no['visible'] = True
    if fault == 'yes_id':
        v.yes['id'] = 7
    elif fault == 'no_id':
        v.no['id'] = 6
    elif fault == 'unowned':
        v.no['owned'] = False
    elif fault == 'disabled':
        v.no['enabled'] = False
    elif fault == 'class':
        v.no['class'] = 'Static'
    elif fault == 'ambiguous':
        v.rows.append({**v.no, 'hwnd': 103, 'visible': False})
    elif fault == 'aliased':
        v.no['hwnd'] = v.yes['hwnd']
    elif fault == 'foreign_dialog':
        v.owned = False
    elif fault == 'changed_hwnd':
        v.foreground = 200
    else:
        v.title = 'Another confirmation'
    with pytest.raises(AssertionError):
        v.ready()
    v.native.PostMessageW.assert_not_called()


def test_missing_then_hidden_pair_never_becomes_acceptance_evidence(native_confirmation):
    v = native_confirmation
    v.rows = []
    assert not v.ready()
    v.rows = [v.yes, v.no]
    assert not v.ready()
    for row in v.rows:
        with pytest.raises(AssertionError):
            HARNESS.native_confirmation_button([row], affirmative=row is v.yes)
    assert not v.actions
    v.native.PostMessageW.assert_not_called()


def test_failed_confirmation_retries_exact_no_before_unwinding_disabled_parent(native_confirmation):
    v = native_confirmation
    assert not v.ready()
    observer = HARNESS.load_helper('jobs_real_refusal_helper',
        PATH.with_name('native_res14_provider_translation_smoke.py'))
    report = {'failures': ['original refusal']}
    state = {'native_confirmation': v.observation}

    class Parent:
        def IsModal(self): return True
        def IsShown(self): return True
        def IsEnabled(self): return 100 not in v.live
        def EndModal(self, value): v.actions.append(('parent ended', value))

    parent = Parent()
    callback = host_callback('failure_cleanup_step', dict(
        state=state, report=report, user32=v.native,
        native_title=lambda: v.title, owns_foreground=lambda: v.owned,
        native_confirmation_controls=v.controls, consent_observer=observer,
        refuse_confirmation_failure=HARNESS.refuse_confirmation_failure,
        os=SimpleNamespace(getpid=lambda: v.process), traceback=HARNESS.traceback,
        timers=[], wx=SimpleNamespace(Dialog=Parent, ID_CANCEL=0, WXK_ESCAPE=27,
            GetTopLevelWindows=lambda: [parent],
            CallLater=lambda delay, action: v.scheduled.append((delay, action))),
        gui=SimpleNamespace(GetMainLoop=lambda: SimpleNamespace(
            ScheduleExit=lambda code: v.actions.append(('outer exit', code)))),
        alive=lambda window: True, simulator=SimpleNamespace(Char=Mock())))
    callback()
    v.native.PostMessageW.assert_not_called()
    assert not v.actions and v.scheduled[-1] == (100, callback)
    v.yes['visible'] = v.no['visible'] = True
    callback()
    v.native.PostMessageW.assert_called_once_with(102, 0x00F5, 0, 0)
    assert not v.actions, 'Posting No is not proof of native retirement.'
    callback()
    v.native.PostMessageW.assert_called_once()
    v.live.remove(100)
    callback()
    assert v.actions == [('outer exit', 1), ('parent ended', 0)]
    assert report['failure_confirmation_cleanup']['native_destroyed'] is True
    assert report['failure_confirmation_cleanup']['acceptance_evidence'] is False
    assert report['failures'][0] == 'original refusal'


@pytest.mark.parametrize('fault', ('foreground', 'title', 'owner'))
def test_failure_cleanup_never_targets_a_replaced_or_foreign_confirmation(native_confirmation, fault):
    v = native_confirmation
    assert not v.ready()
    v.yes['visible'] = v.no['visible'] = True
    if fault == 'foreground': v.foreground = 200
    elif fault == 'title': v.title = 'Unrelated window'
    else: v.owned = False
    observer = Mock()
    with pytest.raises(AssertionError, match='exact owned foreground'):
        HARNESS.refuse_confirmation_failure(v.observation, native=v.native,
            foreground=v.native.GetForegroundWindow, title=lambda: v.title, owned=lambda: v.owned,
            controls=v.controls, observer=observer, process_id=v.process, receipt={})
    observer.reject_owned_confirmation.assert_not_called()
    v.native.PostMessageW.assert_not_called()


def test_first_failure_arms_backstop_and_preserves_receipt_before_live_dispatch(tmp_path):
    actions, timers, scheduled = [], [], []
    report, failed = {'failures': []}, [False]
    original = SimpleNamespace(Stop=lambda: actions.append('normal timer stopped'))
    timers.append(original)
    watchdog = SimpleNamespace(daemon=False, start=lambda: actions.append('backstop started'),
                              cancel=Mock())
    exit_failed, cleanup = object(), object()
    def timer(seconds, callback):
        assert seconds == 5 and callback is exit_failed
        return watchdog
    callback = host_callback('fail', dict(
        failed=failed, report=report, Timer=timer,
        consent_observer=SimpleNamespace(failed_cleanup_exit=exit_failed),
        args=SimpleNamespace(output=tmp_path), json=json, os=HARNESS.os,
        traceback=HARNESS.traceback, fixture=SimpleNamespace(release=SimpleNamespace(set=lambda: None)),
        frame=None, timers=timers, wx=SimpleNamespace(
            CallLater=lambda delay, action: scheduled.append((delay, action))),
        failure_cleanup_step=cleanup))
    callback('original visibility refusal')
    callback('later watchdog')
    receipt = json.loads((tmp_path / 'failure-checkpoint.json').read_text())
    assert receipt == {'status': 'FAIL', 'failures': ['original visibility refusal']}
    assert actions == ['backstop started', 'normal timer stopped']
    assert scheduled == [(0, cleanup)] and watchdog.daemon
    watchdog.cancel.assert_not_called()


def test_failure_console_error_preserves_checkpoint_and_owned_cleanup(tmp_path, monkeypatch):
    actions, scheduled = [], []
    report, failed = {'failures': []}, [False]
    original = SimpleNamespace(Stop=lambda: actions.append('normal timer stopped'))
    watchdog = SimpleNamespace(daemon=False, start=lambda: actions.append('backstop started'),
                               cancel=Mock())
    exit_failed, cleanup = Mock(), object()
    expected = {'status': 'FAIL', 'failures': ['original visibility refusal']}
    original_fsync = HARNESS.os.fsync

    def fsync(fd):
        original_fsync(fd)
        actions.append('checkpoint fsynced')

    def console(text, *, flush):
        assert text == 'FAIL: original visibility refusal' and flush is True
        assert json.loads((tmp_path / 'failure-checkpoint.json').read_text()) == expected
        assert actions == ['backstop started', 'checkpoint fsynced']
        actions.append('console failed')
        raise OSError('synthetic stdout failure')

    def timer(seconds, callback):
        assert seconds == 5 and callback is exit_failed
        return watchdog

    monkeypatch.setattr(HARNESS.os, 'fsync', fsync)
    callback = host_callback('fail', dict(
        failed=failed, report=report, Timer=timer, print=console,
        consent_observer=SimpleNamespace(failed_cleanup_exit=exit_failed),
        args=SimpleNamespace(output=tmp_path), json=json, os=HARNESS.os,
        traceback=HARNESS.traceback, fixture=None, frame=None, timers=[original],
        wx=SimpleNamespace(CallLater=lambda delay, action: scheduled.append((delay, action))),
        failure_cleanup_step=cleanup))
    callback('original visibility refusal')
    assert failed == [True] and report['status'] == 'FAIL'
    assert report['failures'][0] == expected['failures'][0] and len(report['failures']) == 2
    assert 'synthetic stdout failure' in report['failures'][1]
    assert json.loads((tmp_path / 'failure-checkpoint.json').read_text()) == expected
    assert actions == ['backstop started', 'checkpoint fsynced', 'console failed', 'normal timer stopped']
    assert scheduled == [(0, cleanup)] and watchdog.daemon
    watchdog.cancel.assert_not_called()
    exit_failed.assert_not_called()


@pytest.mark.parametrize('fsync_fails', (False, True))
def test_failure_backstop_remains_armed_until_complete_failed_receipt_is_durable(tmp_path, monkeypatch, fsync_fails):
    tree = ast.parse(Path(HARNESS.__file__).read_text(encoding='utf-8'))
    run = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'run')
    outer = next(node for node in run.body if isinstance(node, ast.Try))
    final = outer.finalbody[-1]
    assert isinstance(final, ast.If)
    report = {'status': 'FAIL', 'failures': ['original visibility refusal'], 'cleanup_completed': True}
    actions = []
    original_fsync = HARNESS.os.fsync
    def fsync(fd):
        actions.append('fsync')
        if fsync_fails:
            raise OSError('receipt unavailable')
        original_fsync(fd)
    def cancel():
        assert json.loads((tmp_path / 'result.json').read_text()) == report
        actions.append('cancel')
    monkeypatch.setattr(HARNESS.os, 'fsync', fsync)
    scope = dict(failure_watchdog=SimpleNamespace(cancel=cancel),
        args=SimpleNamespace(output=tmp_path), report=report, json=json, os=HARNESS.os)
    code = compile(ast.Module(body=[final], type_ignores=[]), HARNESS.__file__, 'exec')
    if fsync_fails:
        with pytest.raises(OSError, match='receipt unavailable'):
            exec(code, scope)
        assert actions == ['fsync']
    else:
        exec(code, scope)
        assert actions == ['fsync', 'cancel']


@pytest.mark.parametrize('fault', ('construction', 'start'))
def test_failure_backstop_arm_error_still_terminates_with_nonzero_status(tmp_path, fault):
    report, failed = {'failures': []}, [False]
    observer = HARNESS.load_helper('jobs_real_fail_exit_helper',
        PATH.with_name('native_res14_provider_translation_smoke.py'))
    exit_process = Mock(side_effect=SystemExit(1))

    def exit_failed():
        observer.failed_cleanup_exit(exit_process)

    def arm_failure():
        raise RuntimeError('synthetic backstop ' + fault + ' failure')

    watchdog = SimpleNamespace(daemon=False, start=arm_failure)
    def timer(seconds, callback):
        assert seconds == 5 and callback is exit_failed
        if fault == 'construction':
            arm_failure()
        return watchdog

    scheduled = []
    callback = host_callback('fail', dict(
        failed=failed, report=report, Timer=timer,
        consent_observer=SimpleNamespace(failed_cleanup_exit=exit_failed),
        args=SimpleNamespace(output=tmp_path), json=json, os=HARNESS.os,
        traceback=HARNESS.traceback, fixture=None, frame=None, timers=[],
        wx=SimpleNamespace(CallLater=lambda *values: scheduled.append(values)),
        failure_cleanup_step=object()))
    with pytest.raises(SystemExit) as stopped:
        callback('original visibility refusal')
    assert stopped.value.code == 1
    exit_process.assert_called_once_with(1)
    assert failed == [True] and not scheduled
    assert report['failures'][0] == 'original visibility refusal'
    assert len(report['failures']) == 2
    assert 'Failure backstop could not be armed' in report['failures'][1]
    assert 'synthetic backstop ' + fault + ' failure' in report['failures'][1]
    assert json.loads((tmp_path / 'failure-checkpoint.json').read_text()) == report


@pytest.fixture(params=('en', 'uk'))
def hybrid_read(request, monkeypatch):
    """An already-focused edit and synthetic speech; never native acceptance."""
    language = request.param
    template = ('Provider plan: {completed}/{total} completed; {status}. '
                'Results and costs remain in provider history.')
    uk = {template: 'План запитів: завершено {completed}/{total}; {status}. '
                    'Результати й витрати залишаються в історії запитів.',
          'Completed': 'Завершено'}
    translate = lambda value: uk.get(value, value) if language == 'uk' else value
    expected = translate(template).format(completed=2, total=2, status=translate('Completed'))
    spoken = expected.replace('/', ' слеш ' if language == 'uk' else ' slash ')
    fixture = SimpleNamespace(language=language, translate=translate, expected=expected,
        value=expected, selection='', selected_value=expected, spoken=spoken, emit=True,
        reader_ready=True, reader_closed=[], reader_arguments=None,
        kind='synth_speech', product_pid=33, calls=[], assertions=[], events=[{
            'sequence': 10, 'kind': 'synth_speech', 'pid': 22, 'synth': 'espeak',
            'focus': {'process_id': 33}, 'text': spoken}])
    control = SimpleNamespace(GetValue=lambda: fixture.value, GetHandle=lambda: 0x100000001,
                              GetStringSelection=lambda: fixture.selection)

    def wait(predicate, label, timeout=12):
        yield predicate, label, timeout

    def focus(target):
        assert target is control
        fixture.calls.append('focus')
        # Already focused: no new speech is generated by another SetFocus.
        yield from wait(lambda: True, 'same status remains focused')

    def mark():
        fixture.calls.append('mark')
        return fixture.events[-1]['sequence']

    def press(key, modifiers):
        fixture.calls.append(('press', key, modifiers))
        assert (key, modifiers) == (ord('A'), 2)
        fixture.selection = fixture.selected_value
        if fixture.emit:
            fixture.events.append({'sequence': 11, 'kind': fixture.kind, 'pid': 22,
                'synth': 'espeak', 'focus': {'process_id': fixture.product_pid}, 'text': fixture.spoken})

    class Reader:
        def __init__(self, *arguments):
            fixture.calls.append('reader')
            fixture.reader_arguments = arguments
            assert arguments[-3:] == (control, fixture.expected, True)
        def __call__(self):
            fixture.calls.append('read')
            if fixture.reader_ready and fixture.emit:
                fixture.events.append({'sequence': 11, 'kind': fixture.kind, 'pid': 22,
                    'synth': 'espeak', 'focus': {'process_id': fixture.product_pid}, 'text': fixture.spoken})
            return fixture.reader_ready
        def close(self, *, suppress_errors=False):
            fixture.calls.append('close')
            fixture.reader_closed.append(suppress_errors)

    native = SimpleNamespace(GetForegroundWindow=lambda: 0x200000001)
    simulator = object()
    support = SimpleNamespace(native_functions=lambda: native, NativeReadAll=Reader,
        window_pid=lambda api, hwnd: PROBE.os.getpid())
    def loader(name, path):
        assert path == PROBE.CHECKOUT / 'scripts/windows_nvda_reader_smoke.py'
        return support
    monkeypatch.setattr(PROBE, 'load', loader)

    def speech(after, parts, label):
        fixture.calls.append('speech')
        def observed():
            # Use the unchanged real harness's owned-PID/engine/sequence filter.
            rows = HARNESS.speech_rows(fixture.events, after, nvda_pid=22, product_pid=33)
            return HARNESS.speech_matches(rows, parts)
        yield from wait(observed, 'actual fresh whole-result speech', 15)
        fixture.assertions.append((after, parts, label))

    fixture.context = SimpleNamespace(args=SimpleNamespace(ui_language=language),
        frame=SimpleNamespace(status=control), report={},
        wx=SimpleNamespace(MOD_CONTROL=2, UIActionSimulator=lambda: simulator),
        wait=wait, focus=focus, mark=mark, press=press, speech=speech)
    return fixture


def run_hybrid_read(fixture):
    for predicate, label, timeout in PROBE.read_hybrid_result(fixture.context, fixture.translate):
        assert timeout in (12, 15)
        assert predicate(), label


def test_already_focused_completion_requires_native_full_read_and_fresh_speech(hybrid_read):
    run_hybrid_read(hybrid_read)
    assert hybrid_read.calls == ['focus', 'reader', 'mark', 'speech', 'read', 'close']
    assert hybrid_read.reader_arguments[-3:] == (hybrid_read.context.frame.status, hybrid_read.expected, True)
    assert hybrid_read.reader_arguments[3] is hybrid_read.context.report['hybrid_result_keyboard']
    assert hybrid_read.reader_closed == [False] and hybrid_read.selection == ''
    after, parts, label = hybrid_read.assertions[0]
    assert after == 10 and label == 'whole HYBRID result'
    assert ('завершено 2 слеш 2' if hybrid_read.language == 'uk'
            else '2 slash 2 completed') in parts


@pytest.mark.parametrize('status', ('running', 'partial'))
def test_incomplete_status_is_not_reread_as_a_complete_plan(hybrid_read, status):
    hybrid_read.value = ('Running reviewed provider plan...' if status == 'running'
                         else hybrid_read.expected.replace('2/2', '1/2'))
    with pytest.raises(AssertionError, match='completion status'):
        run_hybrid_read(hybrid_read)
    assert not hybrid_read.calls


def test_incomplete_native_read_does_not_count_as_whole_result(hybrid_read):
    hybrid_read.reader_ready = False
    with pytest.raises(AssertionError, match='fresh whole-result speech'):
        run_hybrid_read(hybrid_read)
    assert not hybrid_read.assertions and hybrid_read.reader_closed == [True]


@pytest.mark.parametrize('defect', ('stale', 'wrong_completed', 'wrong_total', 'generated_only', 'foreign_focus', 'selection_count'))
def test_whole_result_rejects_stale_partial_or_unowned_speech(hybrid_read, defect):
    if defect == 'stale':
        hybrid_read.emit = False
    elif defect == 'wrong_completed':
        hybrid_read.spoken = hybrid_read.spoken.replace('2 ', '1 ', 1)
    elif defect == 'wrong_total':
        slash = 'слеш' if hybrid_read.language == 'uk' else 'slash'
        hybrid_read.spoken = hybrid_read.spoken.replace(slash + ' 2', slash + ' 3')
    elif defect == 'generated_only':
        hybrid_read.kind = 'generated_speech'
    elif defect == 'foreign_focus':
        hybrid_read.product_pid = 44
    elif defect == 'selection_count':
        hybrid_read.spoken = '132 characters selected'
    with pytest.raises(AssertionError, match='fresh whole-result speech'):
        run_hybrid_read(hybrid_read)


def test_restored_policy_refusal_requires_owned_full_selection_and_fresh_speech(hybrid_read):
    from carr_library.ui.provider_job_labels import UK
    translate = lambda value: UK.get(value, value) if hybrid_read.language == 'uk' else value
    expected = translate(PROBE.ACCOUNT_REFUSAL)
    hybrid_read.value = hybrid_read.selected_value = hybrid_read.spoken = expected
    hybrid_read.context.frame.working = False
    dialog = SimpleNamespace(details=hybrid_read.context.frame.status)
    for predicate, label, timeout in PROBE.read_restored_plan_refusal(
            hybrid_read.context, dialog, translate):
        assert timeout in (12, 15)
        assert predicate(), label
    assert hybrid_read.calls == ['focus', 'mark', ('press', ord('A'), 2), 'speech']
    assert hybrid_read.selection == expected
    assert hybrid_read.assertions == [(10, [expected], 'restored plan permission refusal')]


def test_wrapped_refusal_speech_preserves_words_order_and_punctuation(hybrid_read):
    from carr_library.ui.provider_job_labels import UK
    expected = UK[PROBE.ACCOUNT_REFUSAL] if hybrid_read.language == 'uk' else PROBE.ACCOUNT_REFUSAL
    rows = [{'text': expected.replace(' ', ' \n\t  ')}]
    assert HARNESS.speech_matches(rows, [expected])
    assert HARNESS.speech_matches(rows, ['\t' + expected.replace(' ', '\n ') + '\n'])
    assert not HARNESS.speech_matches(rows, [' '.join(reversed(expected.split()))])
    assert not HARNESS.speech_matches(rows, [expected.replace('.', '!', 1)])
    assert not HARNESS.speech_matches(rows, [expected + ' unrelated'])


def test_actual_restored_plan_reaches_the_observed_policy_refusal_before_consent(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import create_backup, restore_backup
    from carr_library.provider_jobs import ProviderJobs
    from carr_library.provider_preferences import ProviderPreferenceStore
    from carr_library.providers import ProviderError
    from carr_library.ui.provider_jobs_dialog import reviewed_plan_policies
    from tests.e2e.test_provider_jobs import setup, start
    case = setup.__wrapped__(tmp_path)
    app = LibraryApp(case.root)
    app.create_workspace('Synthetic restored native-policy contract')
    job, _ = start(case)
    backup = tmp_path / 'backup'
    checksum = create_backup(app, backup)
    restored = restore_backup(backup, tmp_path / 'restored', checksum)
    service = ProviderJobs(restored)
    preferences = ProviderPreferenceStore(restored, service.store)
    plan, state = service.load(job)
    before = {p.name: p.read_bytes() for p in service.folder.iterdir() if p.is_file()}
    with pytest.raises(ProviderError) as caught:
        reviewed_plan_policies(service, preferences, 'library', plan)
    assert str(caught.value) == PROBE.ACCOUNT_REFUSAL
    assert state['status'] == 'queued' and not service.store.profiles() and not case.transport.calls
    assert {p.name: p.read_bytes() for p in service.folder.iterdir() if p.is_file()} == before


def receipts():
    initial = {
        'job_acceptance': {'hybrid': 'PASS', 'default_no': 'PASS', 'saved_output': 'PASS',
            'uncertain_no_replay': 'PASS', 'no_charge_reconciliation': 'PASS', 'actual_requests': 3},
        'controlled_transport': [{'approved_remote': remote, 'request_sha256': str(index) * 64}
                                 for index, remote in enumerate((False, True, True))],
        'protocol_fixture': {'requests': [{'task': task, 'request_sha256': str(index) * 64}
                             for index, task in enumerate(('complete', 'complete', 'cancel'))]},
        'consent_decisions': [{'approved': value, 'default_no': True} for value in (False, True, True, True, False, True)],
        'product_pid': 100,
        'backup': {'status': 'PASS', 'api_authority_exported': False},
        'retained_component': {'state/provider-jobs/history.json': '1' * 64},
    }
    restored = {
        'job_acceptance': {'fresh_process_inert': 'PASS', 'restored_output': 'PASS',
            'restored_no_reconciliation': 'PASS', 'restored_no_send': 'PASS', 'actual_requests': 0},
        'protocol_fixture': {'requests': []},
        'consent_decisions': [],
        'restored_plan_refusal': {'retained_component': {'state/provider-jobs/history.json': '1' * 64},
            'ledger_operations': [], 'profile_count': 0},
        'prior_product_pid': 100, 'product_pid': 200,
    }
    return initial, restored


def test_complete_structured_relationships_are_consistent():
    PROBE.validate_journey_relationships(*receipts())


@pytest.mark.parametrize('defect', (
    'missing_hybrid', 'missing_history', 'partial_request_count', 'remote_relabelled',
    'wire_request_replaced', 'cancellation_response_relabelled', 'restored_replay',
    'restored_transport', 'missing_initial_no', 'missing_reconciliation_no',
    'restored_confirmation', 'missing_restored_refusal', 'changed_restored_component',
    'restored_ledger', 'restored_profiles', 'default_yes', 'same_process', 'unrelated_prior',
    'authority_in_snapshot', 'empty_component', 'untyped_component',
))
def test_relationship_gate_rejects_relabelled_or_incomplete_acceptance(defect):
    first, restored = deepcopy(receipts())
    if defect == 'missing_hybrid':
        first['job_acceptance']['hybrid'] = 'NOT_RUN'
    elif defect == 'missing_history':
        del first['job_acceptance']['no_charge_reconciliation']
    elif defect == 'partial_request_count':
        first['protocol_fixture']['requests'].pop()
    elif defect == 'remote_relabelled':
        first['controlled_transport'][1]['approved_remote'] = False
    elif defect == 'wire_request_replaced':
        first['protocol_fixture']['requests'][1]['request_sha256'] = 'f' * 64
    elif defect == 'cancellation_response_relabelled':
        first['protocol_fixture']['requests'][2]['task'] = 'complete'
    elif defect == 'restored_replay':
        restored['protocol_fixture']['requests'].append(first['protocol_fixture']['requests'][0])
    elif defect == 'restored_transport':
        restored['controlled_transport'] = [first['controlled_transport'][0]]
    elif defect == 'missing_initial_no':
        first['consent_decisions'].pop(0)
    elif defect == 'missing_reconciliation_no':
        first['consent_decisions'].pop(-2)
    elif defect == 'restored_confirmation':
        restored['consent_decisions'].append({'approved': False, 'default_no': True})
    elif defect == 'missing_restored_refusal':
        del restored['restored_plan_refusal']
    elif defect == 'changed_restored_component':
        restored['restored_plan_refusal']['retained_component']['state/provider-jobs/history.json'] = 'f' * 64
    elif defect == 'restored_ledger':
        restored['restored_plan_refusal']['ledger_operations'].append({'state': 'reserved'})
    elif defect == 'restored_profiles':
        restored['restored_plan_refusal']['profile_count'] = 1
    elif defect == 'default_yes':
        first['consent_decisions'][0]['default_no'] = False
    elif defect == 'same_process':
        restored['product_pid'] = first['product_pid']
    elif defect == 'unrelated_prior':
        restored['prior_product_pid'] = 300
    elif defect == 'authority_in_snapshot':
        first['backup']['api_authority_exported'] = True
    elif defect == 'empty_component':
        first['retained_component'] = {}
    elif defect == 'untyped_component':
        first['retained_component'] = {'api-operations.sqlite': '1' * 64}
    with pytest.raises((AssertionError, KeyError)):
        PROBE.validate_journey_relationships(first, restored)


def history_notice_fixture(monkeypatch):
    """Exercise the probe scheduler, not native speech or the product itself."""
    from types import SimpleNamespace
    notice = 'Historical copy: saved results are available; spending and reconciliation permissions are inactive.'
    control = SimpleNamespace(GetHandle=lambda: 0x100000001)
    state = SimpleNamespace(reader_ready=False, transcript='779 characters selected',
        calls=0, recorded=[], closed=[], pid=PROBE.os.getpid(), arguments=None)
    native = SimpleNamespace(GetForegroundWindow=lambda: 0x200000001)
    simulator = object()

    class Reader:
        def __init__(self, *arguments):
            state.arguments = arguments
        def __call__(self):
            state.calls += 1
            return state.reader_ready
        def close(self, *, suppress_errors=False):
            state.closed.append(suppress_errors)

    support = SimpleNamespace(native_functions=lambda: native, NativeReadAll=Reader,
                              window_pid=lambda api, hwnd: state.pid)
    def loader(name, path):
        assert path == PROBE.CHECKOUT / 'scripts/windows_nvda_reader_smoke.py'
        return support
    monkeypatch.setattr(PROBE, 'load', loader)
    def focus(target):
        assert target is control
        yield lambda: True, 'native focus observed', 12
    def speech(after, parts, label):
        assert after == 17 and parts == [notice] and label == 'restored inactive history'
        yield lambda: notice in state.transcript, 'Actual NVDA speech: ' + label, 15
        state.recorded.append(state.transcript)
    report = {}
    wx = SimpleNamespace(UIActionSimulator=lambda: simulator)
    context = dict(focus=focus, speech=speech, mark=lambda: 17, report=report, wx=wx)
    sequence = PROBE.read_inactive_history_notice(context, control, notice)
    focused, _, _ = next(sequence)
    assert focused()
    predicate, label, timeout = next(sequence)
    assert state.arguments == (wx, simulator, native.GetForegroundWindow,
                               report['history_notice_keyboard'], control, notice, True)
    return SimpleNamespace(sequence=sequence, predicate=predicate, state=state,
                           notice=notice, label=label, timeout=timeout)


def test_history_reading_and_actual_speech_share_one_original_deadline(monkeypatch):
    f = history_notice_fixture(monkeypatch)
    assert f.timeout == 15 and f.label == 'Actual NVDA speech: restored inactive history'
    assert not f.predicate() and not f.state.recorded
    f.state.reader_ready = True
    # The observed failure must remain a failure: the selection count is not
    # the complete inactive-permission notice from the owned synth stream.
    assert not f.predicate() and not f.state.recorded
    f.state.transcript = f.notice
    assert f.predicate()
    with pytest.raises(StopIteration):
        next(f.sequence)
    assert f.state.recorded == [f.notice] and f.state.closed == [False]


def test_history_reader_must_finish_before_an_early_matching_speech_event(monkeypatch):
    f = history_notice_fixture(monkeypatch)
    f.state.transcript = f.notice
    assert not f.predicate() and not f.state.recorded
    f.sequence.close()
    assert f.state.closed == [True] and not f.state.recorded


def test_history_notice_timeout_releases_owned_reader_without_granting_speech(monkeypatch):
    f = history_notice_fixture(monkeypatch)
    f.state.reader_ready = True
    assert not f.predicate()
    # The enclosing native scheduler closes its sequence when the unchanged
    # deadline expires; there is no second navigation or speech allowance.
    f.sequence.close()
    assert f.state.closed == [True] and not f.state.recorded


def test_history_notice_pid_change_refuses_before_native_input(monkeypatch):
    f = history_notice_fixture(monkeypatch)
    f.state.pid += 1
    with pytest.raises(AssertionError, match='owned application'):
        f.predicate()
    assert f.state.calls == 0 and not f.state.recorded
    f.sequence.close()
    assert f.state.closed == [True]
