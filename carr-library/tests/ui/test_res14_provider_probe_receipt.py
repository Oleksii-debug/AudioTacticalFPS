"""Independent refusal checks for the native provider evidence boundary."""
import importlib.util
import json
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


@pytest.fixture
def desktop_lifetime():
    wx = SimpleNamespace(EVT_WINDOW_DESTROY=object())
    callbacks = []
    native = SimpleNamespace(live=True)
    native.IsWindow = lambda hwnd: hwnd == 12345 and native.live
    timer = SimpleNamespace(running=True)
    timer.IsRunning = lambda: timer.running
    progress = SimpleNamespace(closed=False, timer=timer)
    frame = SimpleNamespace(_closing=False, operation_progress=progress,
                            Destroy=Mock(side_effect=AssertionError('Raw Destroy bypasses production close.')))
    frame.Bind = lambda kind, callback: callbacks.append((kind, callback))
    frame.GetHandle = lambda: 12345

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

    return SimpleNamespace(wx=wx, gui=gui, frame=frame, native=native,
                           destroyed=destroyed, callbacks=callbacks)


def test_retirement_requires_exact_native_destroy_and_is_idempotent(probe, desktop_lifetime):
    value, state = desktop_lifetime, {}
    route = probe.retire_desktop(value.wx, value.gui, value.frame, state, value.native)
    predicate, description, timeout = next(route)
    assert timeout == 20 and 'native retirement' in description
    assert not predicate()
    value.destroyed(object())
    assert not predicate(), 'A child destroy event cannot release the library root.'
    value.destroyed(value.frame)
    assert not predicate(), 'A same-wrapper event cannot prove HWND death.'
    value.native.live = False
    assert predicate()
    with pytest.raises(StopIteration) as complete:
        next(route)
    assert complete.value.value == dict(destroyed=True, source_hwnd=12345, wx_destroy_identity_observed=True,
        close_requested=True, frame_closing=True, progress_closed=True, progress_timer_stopped=True,
        main_loop_running=True, exit_on_frame_delete=False)
    again = probe.retire_desktop(value.wx, value.gui, value.frame, state, value.native)
    assert next(again)[0]()
    with pytest.raises(StopIteration):
        next(again)
    value.frame.Close.assert_called_once_with()
    value.frame.Destroy.assert_not_called()
    assert len(value.callbacks) == 1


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
        next(probe.retire_desktop(value.wx, value.gui, value.frame, {}, value.native))
    value.frame.Destroy.assert_not_called()


@pytest.mark.parametrize('fault', ['hwnd-still-live', 'stopped-loop', 'automatic-exit'])
def test_retirement_does_not_release_root_before_complete_lifetime(probe, desktop_lifetime, fault):
    value = desktop_lifetime
    route = probe.retire_desktop(value.wx, value.gui, value.frame, {}, value.native)
    next(route)
    value.destroyed(value.frame)
    if fault != 'hwnd-still-live':
        value.native.live = False
    if fault == 'stopped-loop':
        value.gui.running = False
    elif fault == 'automatic-exit':
        value.gui.exit_on_delete = True
    with pytest.raises(AssertionError, match='complete native retirement'):
        next(route)


def test_cleanup_resumes_interrupted_retirement_without_reclosing(probe, desktop_lifetime):
    value, state = desktop_lifetime, {}
    original = probe.retire_desktop(value.wx, value.gui, value.frame, state, value.native)
    next(original)
    original.close()
    value.gui.running = False
    cleanup = probe.retire_desktop(value.wx, value.gui, value.frame, state, value.native, require_main_loop=False)
    predicate, _, _ = next(cleanup)
    assert not predicate()
    value.destroyed(value.frame)
    assert not predicate()
    value.native.live = False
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
    route = probe.retire_desktop(v.wx, v.gui, v.frame, {}, v.native)
    predicate, _, _ = next(route)
    assert not predicate()
    v.native.live = False
    assert predicate()
    with pytest.raises(StopIteration) as complete:
        next(route)
    assert complete.value.value['destroyed'] and not complete.value.value['wx_destroy_identity_observed']


def test_native_retirement_refuses_dead_handle_on_entry(probe, desktop_lifetime):
    v = desktop_lifetime
    v.native.live = False
    with pytest.raises(AssertionError, match='live native HWND'):
        next(probe.retire_desktop(v.wx, v.gui, v.frame, {}, v.native))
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
