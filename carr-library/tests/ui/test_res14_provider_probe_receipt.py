"""Independent refusal checks for the native provider evidence boundary."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def probe():
    path = Path(__file__).with_name('native_res14_provider_translation_smoke.py')
    spec = importlib.util.spec_from_file_location('res14_native_provider_probe_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def native_readback_matches(probe):
    # Execute the actual nested predicate without starting a Windows GUI.
    # The outer speech_since ownership/time filtering remains in the probe.
    tree = ast.parse(Path(probe.__file__).read_text(encoding='utf-8'))
    run = next(node for node in tree.body
               if isinstance(node, ast.FunctionDef) and node.name == 'run_native')
    speech = next(node for node in run.body
                  if isinstance(node, ast.FunctionDef) and node.name == 'speech_since')
    predicate = next(node for node in speech.body
                     if isinstance(node, ast.FunctionDef) and node.name == 'matches')
    code = compile(ast.Module(body=[predicate], type_ignores=[]), probe.__file__, 'exec')

    def matches(texts):
        rows = [{'text': text} for text in texts]
        scope = {'rows': lambda: rows, 'required': [probe.DERIVATIVE]}
        exec(code, scope)
        result = scope['matches']()
        assert rows == [{'text': text} for text in texts]
        return result

    return matches


@pytest.mark.parametrize('texts', [
    # Exact generated_speech207 from original fdb Windows EN artifact16303249365.
    ['CONTROLLED  LOCAL DERIVATIVE:  The archive keeps  this exact text.'],
    ['CONTROLLED  LOCAL DERIVATIVE:', 'The archive keeps\nthis exact text.'],
])
def test_native_readback_accepts_complete_words_across_speech_segments(native_readback_matches, texts):
    assert native_readback_matches(texts)


@pytest.mark.parametrize('text', [
    'CONTROLLED DERIVATIVE: The archive keeps this exact text.',
    'CONTROLLED LOCAL DERIVATIVE: The archive this keeps exact text.',
    'CONTROLLED LOCAL DERIVATIVE The archive keeps this exact text.',
    'CONTROLLED LOCAL DERIVATIVE: The archive keeps this other text.',
    'CONTROLLED LOCAL DERIVATIVE: The archive keeps this exacttext.',
])
def test_native_readback_refuses_changed_words_order_or_punctuation(native_readback_matches, text):
    assert not native_readback_matches([text])


@pytest.fixture
def exports(tmp_path):
    before, after = tmp_path / 'before', tmp_path / 'after'
    before.mkdir()
    after.mkdir()
    for root in (before, after):
        (root / 'original.txt').write_bytes(b'Immutable source.')
        (root / 'translated.txt').write_bytes(b'Accepted derivative.')
    for root, authority in ((before, 'ledger-bound'), (after, 'checkpoint-only')):
        (root / 'translation-provenance.json').write_text(json.dumps({
            'schema': 'carr-translation-export/4', 'quotation_authority': False,
            'source_sha256': 'a' * 64, 'decoded_receipt_evidence': [authority]}), encoding='utf-8')
    return before, after


def test_accepts_exact_payloads_and_explicit_historical_authority(probe, exports):
    before, after = exports
    result = probe.restored_export_evidence(before, after)
    assert result['payload_bytes'] == 'IDENTICAL'
    assert result['before']['original.txt'] == result['after']['original.txt']
    assert result['before']['translation-provenance.json'] != result['after']['translation-provenance.json']
    assert result['provenance_transition'] == {
        'decoded_receipt_evidence': {'before': ['ledger-bound'], 'after': ['checkpoint-only']}}


@pytest.mark.parametrize('change', ['payload', 'extra-file', 'missing-file', 'restored-authority',
                                    'original-authority', 'other-provenance'])
def test_no_other_data_or_authority_change_can_pass(probe, exports, change):
    before, after = exports
    if change == 'payload':
        (after / 'translated.txt').write_bytes(b'Changed derivative.')
    elif change == 'extra-file':
        (after / 'extra.txt').write_bytes(b'Unaccounted output.')
    elif change == 'missing-file':
        (after / 'original.txt').unlink()
    else:
        target = before if change == 'original-authority' else after
        path = target / 'translation-provenance.json'
        value = json.loads(path.read_text(encoding='utf-8'))
        if change == 'restored-authority':
            value['decoded_receipt_evidence'] = ['ledger-bound']
        elif change == 'original-authority':
            value['decoded_receipt_evidence'] = ['checkpoint-only']
        else:
            value['quotation_authority'] = True
        path.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(AssertionError):
        probe.restored_export_evidence(before, after)


def test_nonwindows_cannot_emit_native_pass_or_run_application(probe, tmp_path, monkeypatch):
    monkeypatch.setattr(probe.sys, 'platform', 'linux')
    monkeypatch.setattr(probe, 'run_native', lambda *_: pytest.fail('A native route ran on Linux.'))
    report = tmp_path / 'native.json'
    assert probe.main(['--native', '--source-commit', 'a' * 40, '--report', str(report)]) == 77
    value = json.loads(report.read_text(encoding='utf-8'))
    assert value['status'] == value['nvda'] == value['model_inference'] == 'NOT_RUN'
    assert value['keyboard_events'] == value['consent_decisions'] == []


def test_a_report_cannot_overwrite_earlier_evidence(probe, tmp_path, monkeypatch):
    monkeypatch.setattr(probe.sys, 'platform', 'linux')
    report = tmp_path / 'native.json'
    original = b'Preserved previous native evidence.\n'
    report.write_bytes(original)
    with pytest.raises(FileExistsError):
        probe.main(['--native', '--source-commit', 'a' * 40, '--report', str(report)])
    assert report.read_bytes() == original


def test_isolated_native_interpreter_can_load_owned_nvda_lifecycle(probe):
    code = '''
import importlib.util
from pathlib import Path
import sys
assert sys.flags.isolated
path = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location('res14_probe', path)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
helper = probe.nvda_source_helper()
assert Path(helper.__file__).resolve() == path.with_name('native_nvda_research_smoke.py').resolve()
assert helper.NVDA_VERSION == '2026.3.2'
assert callable(helper.start_nvda) and callable(helper.read_events)
'''
    result = subprocess.run([sys.executable, '-I', '-B', '-c', code, str(Path(probe.__file__).resolve())],
                            capture_output=True, text=True, timeout=15, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_relative_report_binds_nvda_profile_and_log_before_its_cwd_change(probe, tmp_path, monkeypatch):
    checkout, portable = tmp_path / 'checkout', tmp_path / 'portable'
    checkout.mkdir()
    portable.mkdir()
    results = checkout / 'results'
    results.mkdir()
    monkeypatch.chdir(checkout)
    seen = []

    def launch(root, profile, log, synth, *, ui_language):
        # Match the actual pinned NVDA startup order: change cwd first, then
        # interpret --config-path and --log-file. Relative paths would diverge.
        monkeypatch.chdir(root)
        actual_profile, actual_log = profile.absolute(), log.absolute()
        assert actual_profile == results / 'result-nvda/profile'
        assert actual_log == results / 'result-nvda/nvda.log'
        seen.append((actual_profile, actual_log, synth, ui_language))
        return 'owned process', actual_profile / 'resonance-speech.jsonl', 'identity'

    returned = probe.start_nvda_for_report(SimpleNamespace(start_nvda=launch), portable,
                                           Path('results/result.json'), 'uk')
    assert len(seen) == 1 and seen[0][2:] == ('silence', 'uk')
    assert returned[1] == results / 'result-nvda/profile/resonance-speech.jsonl'
    assert not list(portable.iterdir())


@pytest.fixture
def native_review(probe):
    class Text:
        value = probe.DERIVATIVE

        def GetValue(self):
            return self.value

        def GetHandle(self):
            return 0x100000001

        def IsEditable(self):
            return False

        def GetInsertionPoint(self):
            return 0

    control, actions, calls = Text(), [], []
    owner = SimpleNamespace(GetHandle=lambda: 0x200000001)
    state = SimpleNamespace(focus=control, held=set(), turn=0, navigation_turn=-1)
    wx = SimpleNamespace(TextCtrl=Text, Window=SimpleNamespace(FindFocus=lambda: state.focus),
        GetTopLevelParent=lambda _focus: owner,
        WXK_CONTROL=1, WXK_HOME=2, WXK_INSERT=3, WXK_DOWN=4)

    def down(key):
        calls.append(('down', key, state.turn))
        state.held.add(key)
        if key in (wx.WXK_HOME, wx.WXK_DOWN):
            state.navigation_turn = state.turn
        return True

    def up(key):
        calls.append(('up', key, state.turn))
        # The real failing trace reported NVDA+Tab instead of plain Tab.
        # Model the pinned NVDA reinjection window refusing an early release.
        if key not in (wx.WXK_CONTROL, wx.WXK_INSERT) or state.turn != state.navigation_turn:
            state.held.discard(key)
        return True

    def wait(predicate, label, timeout):
        yield predicate, label, timeout

    simulator = SimpleNamespace(KeyDown=down, KeyUp=up)
    driver = probe.read_native_derivative(probe.nvda_source_helper(), wx, simulator,
        owner.GetHandle, actions, control, probe.DERIVATIVE, wait)
    return SimpleNamespace(driver=driver, state=state, actions=actions,
                           calls=calls, control=control)


def test_native_derivative_navigation_waits_for_every_modifier_release(native_review):
    f = native_review
    predicate, label, timeout = next(f.driver)
    assert timeout == 10 and 'modifier release' in label
    for turn in range(8):
        f.state.turn = turn
        assert predicate() is False
    f.state.turn += 1
    assert predicate() is True
    with pytest.raises(StopIteration):
        next(f.driver)
    assert [(edge, key) for edge, key, _ in f.calls] == [
        ('down', 1), ('down', 2), ('up', 2), ('up', 1),
        ('down', 3), ('down', 4), ('up', 4), ('up', 3)]
    assert len({turn for _, _, turn in f.calls}) == 8
    assert not f.state.held
    assert all(row['wx_accepted'] and not row['cleanup'] for row in f.actions)


@pytest.mark.parametrize('edges', [1, 2, 5, 6])
def test_interrupted_derivative_review_releases_only_its_attempted_keys(native_review, edges):
    f = native_review
    predicate, _, _ = next(f.driver)
    for turn in range(edges):
        f.state.turn = turn
        assert predicate() is False
    held = set(f.state.held)
    f.state.turn += 1
    f.driver.close()
    cleanup = [row for row in f.actions if row['cleanup']]
    assert {row['key'] for row in cleanup} == held
    assert all(row['event'] == 'key_up' and row['wx_accepted'] for row in cleanup)
    assert not f.state.held


def test_changed_derivative_refuses_review_before_any_key(native_review):
    f = native_review
    f.control.value += ' changed'
    with pytest.raises(AssertionError, match='changed before review'):
        next(f.driver)
    assert f.calls == []


def test_derivative_review_loses_focus_without_sending_the_next_key(native_review):
    f = native_review
    predicate, _, _ = next(f.driver)
    assert predicate() is False
    f.state.focus = object()
    f.state.turn += 1
    with pytest.raises(RuntimeError, match='immutable control'):
        predicate()
    f.driver.close()
    assert [(edge, key) for edge, key, _ in f.calls] == [('down', 1), ('up', 1)]
    assert not f.state.held


def test_nvda_profile_evidence_must_be_fresh_before_launch(probe, tmp_path):
    folder = tmp_path / 'result-nvda'
    folder.mkdir()
    preserved = folder / 'nvda.log'
    preserved.write_bytes(b'Previous owned log.')
    launch = Mock(side_effect=AssertionError('Existing evidence must stop startup.'))
    with pytest.raises(FileExistsError):
        probe.start_nvda_for_report(SimpleNamespace(start_nvda=launch), tmp_path,
                                   tmp_path / 'result.json', 'en')
    launch.assert_not_called()
    assert preserved.read_bytes() == b'Previous owned log.'


@pytest.fixture
def desktop_lifetime():
    wx = SimpleNamespace(EVT_WINDOW_DESTROY=object())
    callbacks = []
    timer = SimpleNamespace(running=True)
    timer.IsRunning = lambda: timer.running
    progress = SimpleNamespace(closed=False, timer=timer)
    frame = SimpleNamespace(_closing=False, operation_progress=progress,
                            Destroy=Mock(side_effect=AssertionError('Raw Destroy bypasses production close.')))
    frame.GetHandle = Mock(return_value=12345)
    frame.Bind = lambda kind, callback: callbacks.append((kind, callback))
    native_state = SimpleNamespace(live=True, process_id=os.getpid(), thread_id=456)

    def window_process(hwnd, output):
        assert hwnd == 12345
        output._obj.value = native_state.process_id
        return native_state.thread_id

    native = SimpleNamespace(IsWindow=Mock(side_effect=lambda hwnd: hwnd == 12345 and native_state.live),
                             GetWindowThreadProcessId=Mock(side_effect=window_process))

    def close():
        frame._closing = progress.closed = True
        timer.running = False
        return True

    frame.Close = Mock(side_effect=close)
    gui = SimpleNamespace(running=True, exit_on_delete=False, SetTopWindow=Mock())
    gui.IsMainLoopRunning = lambda: gui.running
    gui.GetExitOnFrameDelete = lambda: gui.exit_on_delete

    def destroyed(target):
        event = SimpleNamespace(GetEventObject=lambda: target, Skip=Mock())
        for kind, callback in callbacks:
            assert kind is wx.EVT_WINDOW_DESTROY
            callback(event)
        event.Skip.assert_called_once()

    return SimpleNamespace(wx=wx, gui=gui, frame=frame, destroyed=destroyed, callbacks=callbacks,
                           native=native, native_state=native_state)


def test_retirement_requires_exact_native_destroy_and_is_idempotent(probe, desktop_lifetime):
    value, state = desktop_lifetime, {}
    route = probe.retire_desktop(value.wx, value.gui, value.frame, state, native=value.native)
    predicate, description, timeout = next(route)
    assert timeout == 20 and 'native retirement' in description
    assert not predicate()
    value.destroyed(object())
    assert not predicate(), 'A child destroy event cannot release the library root.'
    value.destroyed(value.frame)
    assert not predicate(), 'A wx notification cannot prove that the captured HWND is gone.'
    value.native_state.live = False
    assert predicate()
    with pytest.raises(StopIteration) as complete:
        next(route)
    assert complete.value.value == dict(destroyed=True, close_requested=True, frame_closing=True,
        progress_closed=True, progress_timer_stopped=True, main_loop_running=True, exit_on_frame_delete=False,
        source_hwnd=12345, source_process_id=os.getpid(), source_thread_id=456,
        wx_destroy_identity_observed=True)
    again = probe.retire_desktop(value.wx, value.gui, value.frame, state, native=value.native)
    assert next(again)[0]()
    with pytest.raises(StopIteration):
        next(again)
    value.frame.Close.assert_called_once_with()
    value.frame.Destroy.assert_not_called()
    value.frame.GetHandle.assert_called_once_with()
    assert value.native.GetWindowThreadProcessId.call_count == 1
    assert len(value.callbacks) == 1


def test_native_window_death_does_not_require_the_same_python_wrapper(probe, desktop_lifetime):
    value = desktop_lifetime
    route = probe.retire_desktop(value.wx, value.gui, value.frame, {}, native=value.native)
    predicate, _, _ = next(route)
    value.destroyed(object())
    assert not predicate()
    value.native_state.live = False
    assert predicate()
    with pytest.raises(StopIteration) as complete:
        next(route)
    assert complete.value.value['destroyed'] is True
    assert complete.value.value['wx_destroy_identity_observed'] is False


@pytest.mark.parametrize('fault', ['zero-hwnd', 'dead-hwnd', 'foreign-process', 'missing-process', 'missing-thread'])
def test_retirement_admits_only_a_live_window_owned_by_this_process(probe, desktop_lifetime, fault):
    value = desktop_lifetime
    if fault == 'zero-hwnd':
        value.frame.GetHandle.return_value = 0
    elif fault == 'dead-hwnd':
        value.native_state.live = False
    elif fault == 'foreign-process':
        value.native_state.process_id = os.getpid() + 1
    elif fault == 'missing-process':
        value.native_state.process_id = 0
    else:
        value.native_state.thread_id = 0
    with pytest.raises(AssertionError, match='HWND'):
        next(probe.retire_desktop(value.wx, value.gui, value.frame, {}, native=value.native))
    value.frame.Close.assert_not_called()
    value.frame.Destroy.assert_not_called()
    value.gui.SetTopWindow.assert_not_called()
    assert not value.callbacks


@pytest.mark.parametrize('fault', ['veto', 'frame-open', 'progress-open', 'timer-running'])
def test_retirement_refuses_incomplete_production_close(probe, desktop_lifetime, fault):
    value = desktop_lifetime
    normal = value.frame.Close.side_effect

    def close():
        if fault == 'veto':
            return False
        normal()
        if fault == 'frame-open':
            value.frame._closing = False
        elif fault == 'progress-open':
            value.frame.operation_progress.closed = False
        elif fault == 'timer-running':
            value.frame.operation_progress.timer.running = True
        return True

    value.frame.Close.side_effect = close
    with pytest.raises(AssertionError):
        next(probe.retire_desktop(value.wx, value.gui, value.frame, {}, native=value.native))
    value.frame.Destroy.assert_not_called()


@pytest.mark.parametrize('fault', ['missing-destroy', 'hwnd-still-live', 'stopped-loop', 'automatic-exit'])
def test_retirement_does_not_release_root_before_complete_lifetime(probe, desktop_lifetime, fault):
    value = desktop_lifetime
    route = probe.retire_desktop(value.wx, value.gui, value.frame, {}, native=value.native)
    next(route)
    if fault != 'missing-destroy':
        value.destroyed(value.frame)
    if fault not in {'missing-destroy', 'hwnd-still-live'}:
        value.native_state.live = False
    if fault == 'stopped-loop':
        value.gui.running = False
    elif fault == 'automatic-exit':
        value.gui.exit_on_delete = True
    with pytest.raises(AssertionError, match='complete native retirement'):
        next(route)


def test_cleanup_resumes_interrupted_retirement_without_reclosing(probe, desktop_lifetime):
    value, state = desktop_lifetime, {}
    original = probe.retire_desktop(value.wx, value.gui, value.frame, state, native=value.native)
    next(original)
    original.close()
    value.gui.running = False
    cleanup = probe.retire_desktop(value.wx, value.gui, value.frame, state,
                                   native=value.native, require_main_loop=False)
    predicate, _, _ = next(cleanup)
    assert not predicate()
    value.destroyed(value.frame)
    assert not predicate()
    value.native_state.live = False
    assert predicate()
    with pytest.raises(StopIteration) as complete:
        next(cleanup)
    assert complete.value.value['destroyed'] and not complete.value.value['main_loop_running']
    value.frame.Close.assert_called_once_with()
    value.frame.Destroy.assert_not_called()


def test_native_probe_resolves_report_relative_paths_before_launch(probe, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder, profile, log = probe.nvda_probe_paths(Path('receipts/result.json'))
    assert folder == tmp_path / 'receipts/result-nvda'
    assert profile == folder / 'profile' and log == folder / 'nvda.log'
    assert all(path.is_absolute() for path in (folder, profile, log))


def test_native_retirement_works_without_same_wrapper_event(probe, desktop_lifetime):
    v = desktop_lifetime
    route = probe.retire_desktop(v.wx, v.gui, v.frame, {}, native=v.native)
    predicate, _, _ = next(route)
    assert not predicate()
    v.native_state.live = False
    assert predicate()
    with pytest.raises(StopIteration) as complete:
        next(route)
    assert complete.value.value['destroyed'] and not complete.value.value['wx_destroy_identity_observed']


def test_native_retirement_refuses_dead_handle_on_entry(probe, desktop_lifetime):
    v = desktop_lifetime
    v.native_state.live = False
    with pytest.raises(AssertionError, match='live native HWND'):
        next(probe.retire_desktop(v.wx, v.gui, v.frame, {}, native=v.native))
    v.frame.Close.assert_not_called()


@pytest.mark.parametrize('caption,identifier,decision', [('Yes', 0, True), ('Так', 6, True),
    ('&Yes', 5103, True), ('No', 0, False), ('Ні', 7, False), ('&No', 5104, False)])
def test_unique_native_consent_semantics(probe, caption, identifier, decision):
    row = dict(hwnd=123, caption=caption, id=identifier, owned=True, visible=True, enabled=True, **{'class': 'Button'})
    assert probe.native_confirmation_button([row], affirmative=decision) == row


@pytest.mark.parametrize('fault', ['contradictory', 'disabled', 'unowned', 'hidden', 'wrong_class', 'ambiguous'])
def test_native_consent_refuses_untrusted_button(probe, fault):
    row = dict(hwnd=123, caption='Yes', id=0, owned=True, visible=True, enabled=True, **{'class': 'Button'})
    if fault == 'contradictory':
        row['id'] = 7
    elif fault == 'disabled':
        row['enabled'] = False
    elif fault == 'unowned':
        row['owned'] = False
    elif fault == 'hidden':
        row['visible'] = False
    elif fault == 'wrong_class':
        row['class'] = 'Static'
    rows = [row, {**row, 'hwnd': 456}] if fault == 'ambiguous' else [row]
    with pytest.raises(AssertionError, match='Native confirmation button'):
        probe.native_confirmation_button(rows, affirmative=True)


@pytest.fixture
def consent_window():
    state = SimpleNamespace(windows={100: (42, 7), 101: (42, 7), 102: (42, 7),
                                    200: (42, 7), 201: (42, 8), 202: (99, 7)},
                            visible=True, enabled=True, button_id=0)

    def owner(hwnd, output):
        process, thread = state.windows.get(hwnd, (0, 0))
        output._obj.value = process
        return thread

    native = SimpleNamespace(IsWindow=lambda hwnd: hwnd in state.windows,
        GetWindowThreadProcessId=owner,
        IsChild=lambda parent, child: parent == 100 and child in {101, 102, 201, 202},
        IsWindowVisible=lambda hwnd: state.visible,
        IsWindowEnabled=lambda hwnd: state.enabled,
        GetDlgCtrlID=lambda hwnd: state.button_id,
        PostMessageW=Mock(return_value=1))
    no = dict(hwnd=101, caption='No', id=0, owned=True, visible=True, enabled=True, **{'class': 'Button'})
    yes = {**no, 'hwnd': 102, 'caption': 'Yes'}
    boundary = {'event_index': 1, 'sequence': 102, 'perf_counter_ns': 359200000000}
    # Actual generated_speech shape retained from the failed 22cad EN run:
    # TaskDialog text is accessible even when native child captions omit it.
    speech = dict(sequence=103, kind='generated_speech', pid=3444,
        perf_counter_ns=359579684000, synth='silence',
        text='Approve supported-language discovery dialog Contact this selected local translator at '
             'http://127.0.0.1:56356 for its declared language pairs? No selected text or credential is sent.',
        focus={'process_id': 42, 'window_handle': 101, 'name': 'No'})
    return SimpleNamespace(native=native, state=state, no=no, yes=yes,
                           boundary=boundary, speech=speech)


@pytest.mark.parametrize('focus_hwnd', [100, 101])
def test_consent_uses_fresh_owned_dialog_or_child_accessibility_text(probe, consent_window, focus_hwnd):
    v = consent_window
    v.speech['focus']['window_handle'] = focus_hwnd
    stale = {**v.speech, 'sequence': 102, 'perf_counter_ns': 359100000000}
    evidence = probe.confirmation_speech_evidence([stale, v.speech], v.boundary,
        native=v.native, dialog_hwnd=100, observer_pid=3444, process_id=42,
        required=['http://127.0.0.1:56356', 'No selected text or credential is sent.'])
    assert evidence['source'] == 'owned NVDA generated_speech'
    assert evidence['boundary'] == v.boundary
    assert evidence['dialog_hwnd'] == 100 and evidence['dialog_thread_id'] == 7
    assert evidence['events'] == [v.speech]
    assert evidence['observed_content'] == v.speech['text']
    v.native.PostMessageW.assert_not_called()


@pytest.mark.parametrize('fault', ['old-index', 'old-sequence', 'old-clock', 'wrong-kind',
    'wrong-observer', 'wrong-synth', 'wrong-app', 'sibling', 'other-thread', 'foreign-child',
    'dead-child', 'missing-endpoint', 'different-case', 'missing-model', 'missing-text-length'])
def test_consent_cannot_borrow_stale_foreign_or_inexact_speech(probe, consent_window, fault):
    v = consent_window
    required = ['http://127.0.0.1:56356']
    if fault == 'old-index':
        v.boundary['event_index'] = 2
    elif fault == 'old-sequence':
        v.speech['sequence'] = v.boundary['sequence']
    elif fault == 'old-clock':
        v.speech['perf_counter_ns'] = v.boundary['perf_counter_ns']
    elif fault == 'wrong-kind':
        v.speech['kind'] = 'synth_speech'
    elif fault == 'wrong-observer':
        v.speech['pid'] += 1
    elif fault == 'wrong-synth':
        v.speech['synth'] = 'espeak'
    elif fault == 'wrong-app':
        v.speech['focus']['process_id'] += 1
    elif fault in {'sibling', 'other-thread', 'foreign-child'}:
        v.speech['focus']['window_handle'] = {'sibling': 200, 'other-thread': 201, 'foreign-child': 202}[fault]
    elif fault == 'dead-child':
        del v.state.windows[101]
    elif fault == 'missing-endpoint':
        required = ['http://127.0.0.1:56357']
    elif fault == 'different-case':
        required = ['HTTP://127.0.0.1:56356']
    elif fault == 'missing-model':
        required.append('controlled-selected-runtime')
    else:
        required.append('Text length: 40 characters.')
    assert probe.confirmation_speech_evidence([{}, v.speech], v.boundary,
        native=v.native, dialog_hwnd=100, observer_pid=3444, process_id=42,
        required=required) is None
    v.native.PostMessageW.assert_not_called()


@pytest.mark.parametrize('fault', ['empty-requirements', 'empty-string', 'dead-dialog',
                                    'foreign-dialog', 'invalid-boundary'])
def test_consent_refuses_unbound_content_requests(probe, consent_window, fault):
    v = consent_window
    required = ['http://127.0.0.1:56356']
    if fault == 'empty-requirements':
        required = []
    elif fault == 'empty-string':
        required = ['']
    elif fault == 'dead-dialog':
        del v.state.windows[100]
    elif fault == 'foreign-dialog':
        v.state.windows[100] = (99, 7)
    else:
        v.boundary['event_index'] = -1
    with pytest.raises(AssertionError, match='consent'):
        probe.confirmation_speech_evidence([{}, v.speech], v.boundary,
            native=v.native, dialog_hwnd=100, observer_pid=3444, process_id=42, required=required)


def test_consent_mark_precedes_synchronous_activation_speech(probe):
    events, order = [], []

    def focus():
        order.append('focus start')
        yield 'focus pending'
        events.append({'sequence': 8})
        order.append('focus ready')

    def mark():
        order.append('observation mark')
        return probe.confirmation_event_mark(events, 100)

    def activate():
        order.append('activation')
        events.append({'sequence': 9, 'text': 'Actual dialog text emitted during native activation'})

    route = probe.observed_activation(focus(), mark, activate)
    assert next(route) == 'focus pending'
    assert order == ['focus start']
    with pytest.raises(StopIteration) as complete:
        next(route)
    assert complete.value.value == {'event_index': 1, 'sequence': 8, 'perf_counter_ns': 100}
    assert order == ['focus start', 'focus ready', 'observation mark', 'activation']
    assert events[complete.value.value['event_index']]['sequence'] == 9


@pytest.mark.parametrize('sequences,clock', [([2, 1], 10), ([1, 1], 10), ([True], 10), ([1], 0)])
def test_consent_boundary_refuses_ambiguous_source_events(probe, sequences, clock):
    with pytest.raises(AssertionError, match='observation boundary'):
        probe.confirmation_event_mark([{'sequence': value} for value in sequences], clock)


def test_failure_cleanup_posts_only_exact_owned_semantic_no(probe, consent_window):
    v = consent_window
    receipt = probe.reject_owned_confirmation(v.native, 100, [v.yes, v.no], process_id=42)
    v.native.PostMessageW.assert_called_once_with(101, 0x00F5, 0, 0)
    assert receipt == {'dialog_hwnd': 100, 'button_hwnd': 101, 'button_id': 0,
        'button_caption': 'No', 'method': 'owned semantic No BM_CLICK', 'acceptance_evidence': False}
    assert v.native.IsWindow(100), 'Posting a refusal is not native window retirement evidence.'


@pytest.mark.parametrize('fault', ['foreign-dialog', 'dead-dialog', 'foreign-child', 'other-thread',
    'not-child', 'dead-child', 'hidden', 'disabled', 'changed-id', 'ambiguous', 'yes-only', 'post-failure'])
def test_failure_cleanup_never_clicks_unproven_or_affirmative_button(probe, consent_window, fault):
    v = consent_window
    rows = [v.no, v.yes]
    if fault == 'foreign-dialog':
        v.state.windows[100] = (99, 7)
    elif fault == 'dead-dialog':
        del v.state.windows[100]
    elif fault == 'foreign-child':
        v.state.windows[101] = (99, 7)
    elif fault == 'other-thread':
        v.state.windows[101] = (42, 8)
    elif fault == 'not-child':
        v.no['hwnd'] = 200
    elif fault == 'dead-child':
        del v.state.windows[101]
    elif fault == 'hidden':
        v.state.visible = False
    elif fault == 'disabled':
        v.state.enabled = False
    elif fault == 'changed-id':
        v.state.button_id = 6
    elif fault == 'ambiguous':
        rows.append({**v.no, 'hwnd': 102})
    elif fault == 'yes-only':
        rows = [v.yes]
    else:
        v.native.PostMessageW.return_value = 0
    with pytest.raises(AssertionError):
        probe.reject_owned_confirmation(v.native, 100, rows, process_id=42)
    if fault == 'post-failure':
        v.native.PostMessageW.assert_called_once_with(101, 0x00F5, 0, 0)
    else:
        v.native.PostMessageW.assert_not_called()


def test_failure_cleanup_deadline_cannot_be_suppressed_by_logging(probe, monkeypatch):
    exit_process = Mock()
    monkeypatch.setattr('builtins.print', Mock(side_effect=OSError('receipt unavailable')))
    with pytest.raises(OSError, match='receipt unavailable'):
        probe.failed_cleanup_exit(exit_process)
    exit_process.assert_called_once_with(1)


def menu_wrapper(command_ids):
    items = [SimpleNamespace(GetId=lambda identifier=identifier: identifier,
                            IsSeparator=lambda identifier=identifier: identifier is None)
             for identifier in command_ids]
    return SimpleNamespace(GetMenuItems=lambda: items)


def test_native_menu_admits_a_fresh_wrapper_with_the_same_exact_commands(probe):
    source, event = menu_wrapper((101, None, 205, 309)), menu_wrapper((101, None, 205, 309))
    assert source is not event
    assert probe.native_menu_matches(source, (101, 205, 309))
    assert probe.native_menu_matches(event, (101, 205, 309))


@pytest.mark.parametrize('observed,expected', [
    (None, (101, 205, 309)),
    ((101, 205, 310), (101, 205, 309)),
    ((205, 101, 309), (101, 205, 309)),
    ((101, 205), (101, 205, 309)),
    ((101, 205, 309, 401), (101, 205, 309)),
    ((101, 101), (101, 101)),
    ((), ()),
    (tuple(range(65)), tuple(range(65))),
])
def test_native_menu_refuses_missing_foreign_or_ambiguous_commands(probe, observed, expected):
    event = None if observed is None else menu_wrapper(observed)
    assert not probe.native_menu_matches(event, expected)


@pytest.mark.parametrize('focus_hwnd', [100, 101])
def test_consent_exact_owned_audible_espeak_variant(probe, consent_window, focus_hwnd):
    v = consent_window
    v.speech.update(kind='synth_speech', synth='espeak')
    v.speech['focus']['window_handle'] = focus_hwnd
    evidence = probe.confirmation_speech_evidence([{}, v.speech], v.boundary,
        native=v.native, dialog_hwnd=100, observer_pid=3444, process_id=42,
        required=['http://127.0.0.1:56356', 'No selected text or credential is sent.'],
        event_kind='synth_speech', synth='espeak')
    assert evidence['source'] == 'owned NVDA synth_speech'
    assert evidence['events'] == [v.speech] and evidence['dialog_hwnd'] == 100


@pytest.mark.parametrize('fault', ['old-clock', 'old-sequence', 'other-process',
    'other-observer', 'other-thread', 'sibling', 'dead-child', 'silent-event', 'wrong-content'])
def test_audible_consent_retains_exact_observation_boundaries(probe, consent_window, fault):
    v = consent_window
    v.speech.update(kind='synth_speech', synth='espeak')
    if fault == 'old-clock': v.speech['perf_counter_ns'] = v.boundary['perf_counter_ns']
    elif fault == 'old-sequence': v.speech['sequence'] = v.boundary['sequence']
    elif fault == 'other-process': v.speech['focus']['process_id'] = 999
    elif fault == 'other-observer': v.speech['pid'] = 999
    elif fault == 'other-thread': v.speech['focus']['window_handle'] = 201
    elif fault == 'sibling': v.speech['focus']['window_handle'] = 200
    elif fault == 'dead-child': del v.state.windows[101]
    elif fault == 'silent-event': v.speech.update(kind='generated_speech', synth='silence')
    elif fault == 'wrong-content': v.speech['text'] = 'another request'
    assert probe.confirmation_speech_evidence([{}, v.speech], v.boundary,
        native=v.native, dialog_hwnd=100, observer_pid=3444, process_id=42,
        required=['http://127.0.0.1:56356'], event_kind='synth_speech', synth='espeak') is None


@pytest.mark.parametrize('event_kind,synth', [('synth_speech', 'silence'),
    ('generated_speech', 'espeak'), ('', ''), ('unowned', 'espeak')])
def test_consent_rejects_unqualified_observer_modes(probe, consent_window, event_kind, synth):
    v = consent_window
    with pytest.raises(AssertionError, match='consent'):
        probe.confirmation_speech_evidence([{}, v.speech], v.boundary,
            native=v.native, dialog_hwnd=100, observer_pid=3444, process_id=42,
            required=['http://127.0.0.1:56356'], event_kind=event_kind, synth=synth)


@pytest.fixture
def paired_consent(consent_window):
    v = consent_window
    # The source/synth text distinction matches the retained actual EN/UK
    # disclosure events. The causal fields here are controlled source fixtures;
    # earlier native recordings without the new producer fields stay unpaired.
    raw = json.loads(json.dumps(v.speech))
    raw.update(synth='espeak', commands=['FocusLossCancellableSpeechCommand'])
    audible = json.loads(json.dumps(raw))
    audible.update(sequence=104, kind='synth_speech', perf_counter_ns=raw['perf_counter_ns'] + 10,
        text=raw['text'].replace('http://127.0.0.1:56356', 'http: slash slash 127.0.0.1:56356'),
        commands=['LangChangeCommand', 'IndexCommand'], speech_indices=[17],
        speech_link={'schema': 'nvda-generated-synth-link/1',
                     'generated_sequence': raw['sequence'], 'utterance_index': 17})
    return SimpleNamespace(native=v.native, state=v.state, boundary=v.boundary,
                           raw=raw, audible=audible, events=[{}, raw, audible])


def paired_receipt(probe, value, required=None):
    return probe.paired_confirmation_speech_evidence(value.events, value.boundary,
        native=value.native, dialog_hwnd=100, observer_pid=3444, process_id=42,
        required=['http://127.0.0.1:56356', 'No selected text or credential is sent.']
            if required is None else required)


@pytest.mark.parametrize('focus_hwnd', [100, 101])
@pytest.mark.parametrize('spoken_slash', ['slash', 'слеш'])
def test_paired_consent_retains_exact_raw_endpoint_and_its_actual_spoken_form(
        probe, paired_consent, focus_hwnd, spoken_slash):
    v = paired_consent
    for row in (v.raw, v.audible):
        row['focus']['window_handle'] = focus_hwnd
    v.audible['text'] = v.audible['text'].replace('slash', spoken_slash)
    before = json.loads(json.dumps(v.events))
    assert 'http://127.0.0.1:56356' not in v.audible['text']
    receipt = paired_receipt(probe, v)
    assert receipt['source'] == 'owned NVDA generated_speech causally linked to synth_speech'
    assert receipt['events'] == [v.raw] and receipt['audible_events'] == [v.audible]
    assert receipt['events'][0] is v.raw and receipt['audible_events'][0] is v.audible
    assert receipt['observed_content'] == v.raw['text']
    assert receipt['audible_content'] == v.audible['text']
    assert receipt['bindings'] == [{**v.audible['speech_link'], 'synth_sequence': 104}]
    assert receipt['boundary'] == v.boundary and receipt['dialog_hwnd'] == 100
    assert receipt['dialog_thread_id'] == 7
    assert paired_receipt(probe, v) == receipt, 'Polling must not consume immutable evidence.'
    assert v.events == before, 'Neither raw text nor observed speech may be rewritten.'
    v.native.PostMessageW.assert_not_called()


@pytest.mark.parametrize('fault', ['missing-link', 'wrong-schema', 'extra-link-field',
    'missing-source', 'boolean-source', 'wrong-index', 'negative-index', 'boolean-index',
    'missing-indices', 'duplicate-indices', 'boolean-indices', 'missing-index-command',
    'raw-missing-command', 'raw-extra-command', 'empty-audible', 'generated-only',
    'audible-only', 'same-dialog-adjacency'])
def test_paired_consent_cannot_infer_a_causal_link_from_nearby_text(probe, paired_consent, fault):
    v = paired_consent
    link = v.audible['speech_link']
    if fault == 'missing-link': del v.audible['speech_link']
    elif fault == 'wrong-schema': link['schema'] = 'adjacent-events/1'
    elif fault == 'extra-link-field': link['inferred'] = True
    elif fault == 'missing-source': link['generated_sequence'] = 999
    elif fault == 'boolean-source': link['generated_sequence'] = True
    elif fault == 'wrong-index': link['utterance_index'] = 18
    elif fault == 'negative-index': link['utterance_index'] = -1
    elif fault == 'boolean-index': link['utterance_index'] = True
    elif fault == 'missing-indices': del v.audible['speech_indices']
    elif fault == 'duplicate-indices': v.audible['speech_indices'] = [17, 17]
    elif fault == 'boolean-indices': v.audible['speech_indices'] = [True]
    elif fault == 'missing-index-command': v.audible['commands'] = ['LangChangeCommand']
    elif fault == 'raw-missing-command': v.raw['commands'] = []
    elif fault == 'raw-extra-command': v.raw['commands'].append('FocusLossCancellableSpeechCommand')
    elif fault == 'empty-audible': v.audible['text'] = ' \n '
    elif fault == 'generated-only': v.events = [{}, v.raw]
    elif fault == 'audible-only': v.events = [{}, v.audible]
    else:
        del v.audible['speech_link']
        v.audible['text'] = v.raw['text']
    assert paired_receipt(probe, v) is None
    v.native.PostMessageW.assert_not_called()


@pytest.mark.parametrize('side', ['raw', 'audible'])
@pytest.mark.parametrize('fault', ['old-sequence', 'old-clock', 'wrong-kind', 'wrong-synth',
    'wrong-observer', 'wrong-process', 'other-thread', 'sibling', 'foreign-child', 'focus-snapshot'])
def test_both_paired_observations_require_fresh_exact_dialog_ownership(
        probe, paired_consent, side, fault):
    v = paired_consent
    row = getattr(v, side)
    if fault == 'old-sequence': row['sequence'] = v.boundary['sequence']
    elif fault == 'old-clock': row['perf_counter_ns'] = v.boundary['perf_counter_ns']
    elif fault == 'wrong-kind': row['kind'] = 'focus'
    elif fault == 'wrong-synth': row['synth'] = 'silence'
    elif fault == 'wrong-observer': row['pid'] += 1
    elif fault == 'wrong-process': row['focus']['process_id'] += 1
    elif fault == 'other-thread': row['focus']['window_handle'] = 201
    elif fault == 'sibling': row['focus']['window_handle'] = 200
    elif fault == 'foreign-child': row['focus']['window_handle'] = 202
    else: row['focus']['name'] = 'A different current object'
    assert paired_receipt(probe, v) is None


@pytest.mark.parametrize('fault', ['source-before-index', 'source-after-synth-row',
    'source-after-synth-sequence', 'source-after-synth-clock', 'equal-clock', 'dead-child'])
def test_paired_consent_cannot_borrow_old_future_or_dead_source_events(probe, paired_consent, fault):
    v = paired_consent
    if fault == 'source-before-index': v.boundary['event_index'] = 2
    elif fault == 'source-after-synth-row': v.events = [{}, v.audible, v.raw]
    elif fault == 'source-after-synth-sequence':
        v.raw['sequence'] = 105
        v.audible['speech_link']['generated_sequence'] = 105
    elif fault == 'source-after-synth-clock':
        v.raw['perf_counter_ns'] = v.audible['perf_counter_ns'] + 1
    elif fault == 'equal-clock': v.raw['perf_counter_ns'] = v.audible['perf_counter_ns']
    else: del v.state.windows[101]
    assert paired_receipt(probe, v) is None


@pytest.mark.parametrize('fault', ['duplicate-source', 'duplicate-synth', 'reused-source',
                                 'reused-index', 'reused-synth-sequence'])
def test_paired_consent_refuses_replayed_or_ambiguous_linkage(probe, paired_consent, fault):
    v = paired_consent
    if fault == 'duplicate-source':
        v.events.insert(1, json.loads(json.dumps(v.raw)))
    elif fault == 'duplicate-synth':
        v.events.append(json.loads(json.dumps(v.audible)))
    elif fault == 'reused-source':
        extra = json.loads(json.dumps(v.audible))
        extra.update(sequence=105, perf_counter_ns=v.audible['perf_counter_ns'] + 1,
                     speech_indices=[18])
        extra['speech_link']['utterance_index'] = 18
        v.events.append(extra)
    else:
        raw, audible = json.loads(json.dumps([v.raw, v.audible]))
        raw.update(sequence=105, perf_counter_ns=v.raw['perf_counter_ns'] + 1)
        audible.update(sequence=107, perf_counter_ns=v.audible['perf_counter_ns'] + 1)
        audible['speech_link']['generated_sequence'] = 105
        v.audible['sequence'] = 106
        if fault == 'reused-synth-sequence':
            audible.update(sequence=106, speech_indices=[18])
            audible['speech_link']['utterance_index'] = 18
        v.events = [{}, v.raw, raw, v.audible, audible]
    assert paired_receipt(probe, v) is None


@pytest.mark.parametrize('fault', ['endpoint-case', 'other-port', 'unlinked-extra-clause',
                                  'only-audible-has-endpoint'])
def test_paired_consent_preserves_literal_raw_disclosure_requirements(probe, paired_consent, fault):
    v = paired_consent
    required = ['http://127.0.0.1:56356']
    if fault == 'endpoint-case': required = ['HTTP://127.0.0.1:56356']
    elif fault == 'other-port': required = ['http://127.0.0.1:56357']
    elif fault == 'unlinked-extra-clause':
        extra = json.loads(json.dumps(v.raw))
        extra.update(sequence=105, perf_counter_ns=v.audible['perf_counter_ns'] + 1,
                     text='Estimated cost approved: USD 7.')
        v.events.append(extra)
        required.append(extra['text'])
    else:
        v.audible['text'] = v.raw['text']
        v.raw['text'] = 'A different request without an endpoint.'
    assert paired_receipt(probe, v, required) is None


@pytest.mark.parametrize('fault', ['empty-requirements', 'empty-string', 'dead-dialog',
                                 'foreign-dialog', 'invalid-boundary'])
def test_paired_consent_refuses_unbound_requests(probe, paired_consent, fault):
    v = paired_consent
    required = ['http://127.0.0.1:56356']
    if fault == 'empty-requirements': required = []
    elif fault == 'empty-string': required = ['']
    elif fault == 'dead-dialog': del v.state.windows[100]
    elif fault == 'foreign-dialog': v.state.windows[100] = (99, 7)
    else: v.boundary['event_index'] = -1
    with pytest.raises(AssertionError, match='consent'):
        paired_receipt(probe, v, required)
