"""Refuse false OCR/NVDA PASS from labels, stale speech or foreign controls.

These are source contract tests using synthetic observation records. They do
not execute NVDA, native Windows keys, eSpeak or render audio.
"""
import importlib.util
import json
import os
from pathlib import Path
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('res10_nvda_ocr_evidence',
                                             ROOT / 'scripts/windows_nvda_ocr_smoke.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)
NAME = 'Automatic language review within selected models'


def records(*, checked=False, name=NAME):
    focus = dict(process_id=73, window_handle=101, name=name, role='CHECKBOX',
                 states=['FOCUSED', 'CHECKED'] if checked else ['FOCUSED'])
    return [dict(sequence=2, kind='focus', pid=19, **focus),
            dict(sequence=3, kind='synth_speech', pid=19, focus=focus.copy(), synth='espeak',
                 text=name + (' checked' if checked else ' not checked')),
            dict(sequence=4, kind='synth_done', pid=19, synth='espeak')]


def match(rows, **changes):
    args = dict(after=1, nvda_pid=19, target_pid=73, handle=101,
                name=NAME, checked=False, require_focus=True)
    args.update(changes)
    return probe.matching_speech(rows, **args)


@pytest.mark.parametrize('checked', [False, True])
def test_fresh_owned_checkbox_focus_speech_and_completion_are_required(checked):
    proof = match(records(checked=checked), checked=checked)
    assert proof['speech']['sequence'] == 3 and proof['completed'] == 4
    assert proof['focus_sequence'] == 2


@pytest.mark.parametrize('kind', ['focus', 'generated_speech', 'speech', 'queued_speech'])
def test_product_or_queued_text_does_not_replace_actual_synthesizer_input(kind):
    rows = records()
    rows[1]['kind'] = kind
    assert match(rows) is None


@pytest.mark.parametrize('field,value', [
    ('process_id', 74), ('window_handle', 102), ('name', 'Different control'), ('name', None),
    ('role', 'BUTTON'), ('states', ['FOCUSED', 'CHECKED']), ('states', None),
    ('states', ['FOCUSED', None]), ('states', []),
])
def test_other_control_or_wrong_native_state_never_qualifies(field, value):
    rows = records()
    rows[1]['focus'][field] = value
    assert match(rows) is None


@pytest.mark.parametrize('mutation', ['stale', 'no-focus', 'late-focus', 'no-done',
                                     'early-done', 'foreign-done', 'foreign-speech', 'silence'])
def test_missing_fresh_focus_speech_or_owned_completion_is_rejected(mutation):
    rows = records()
    if mutation == 'stale':
        assert match(rows, after=3) is None
        return
    if mutation == 'no-focus':
        rows.pop(0)
    elif mutation == 'late-focus':
        rows[0]['sequence'] = 5
    elif mutation == 'no-done':
        rows.pop()
    elif mutation == 'early-done':
        rows[2]['sequence'] = 2
    elif mutation == 'foreign-done':
        rows[2]['pid'] = 21
    elif mutation == 'foreign-speech':
        rows[1]['pid'] = 21
    elif mutation == 'silence':
        rows[1]['synth'] = 'silence'
    assert match(rows) is None


def test_checked_word_inside_not_checked_cannot_claim_positive_state():
    rows = records(checked=True)
    rows[1]['text'] = NAME + ' not checked'
    assert match(rows, checked=True) is None


@pytest.mark.parametrize('interruption', ['foreign-focus', 'same-focus', 'foreign-speech',
                                         'different-synth', 'foreign-pid', 'observer-stopped'])
def test_another_utterance_cannot_complete_the_previous_control(interruption):
    rows = records()[:2]
    if interruption in ('foreign-focus', 'same-focus'):
        event = dict(rows[0], sequence=4)
        if interruption == 'foreign-focus':
            event.update(name='Cancel', window_handle=102, role='BUTTON')
    elif interruption in ('foreign-speech', 'different-synth'):
        event = dict(rows[1], sequence=4, focus=dict(rows[1]['focus']))
        if interruption == 'foreign-speech':
            event['focus'].update(name='Cancel', window_handle=102, role='BUTTON')
            event['text'] = 'Cancel button'
        else:
            event['synth'] = 'silence'
    elif interruption == 'foreign-pid':
        event = dict(sequence=4, pid=20, kind='synth_speech')
    else:
        event = dict(sequence=4, pid=19, kind='observer_stopped')
    rows.extend([event, dict(sequence=5, pid=19, kind='synth_done', synth='espeak')])
    assert match(rows) is None


def test_completed_nonmatching_batch_cannot_supply_words_to_later_batch():
    rows = records()
    rows[1]['text'] = NAME
    rows.extend([dict(rows[1], sequence=5, text='not checked'),
                 dict(rows[2], sequence=6)])
    assert match(rows) is None


def test_split_actual_speech_with_same_focus_and_one_completion_is_retained():
    rows = records()[:2]
    rows[1]['text'] = NAME
    rows.extend([dict(rows[1], sequence=4, text='not checked'),
                 dict(sequence=5, pid=19, kind='synth_done', synth='espeak')])
    proof = match(rows)
    assert proof is not None and proof['completed'] == 5
    assert [row['sequence'] for row in proof['speech_records']] == [3, 4]


def test_control_state_without_spoken_state_is_insufficient():
    rows = records()
    rows[1]['text'] = NAME
    assert match(rows) is None


def test_checkbox_toggle_uses_fresh_state_speech_without_an_invented_focus_event():
    rows = records(checked=True)[1:]
    rows[0]['text'] = 'checked'
    assert match(rows, checked=True, require_focus=False) is not None
    assert match(rows, checked=True, require_focus=True) is None


def test_ukrainian_native_mnemonic_caption_keeps_the_exact_accessible_identity():
    name = 'Автоматична перевірка мови в межах вибраних моделей'
    caption = name + ' (L)'
    assert match(records(name=caption), name=name, native_caption=caption) is not None
    assert match(records(name=caption), name=name) is None
    assert match(records(name=name + ' other'), name=name, native_caption=caption) is None


def test_button_needs_fresh_actual_name_and_speech_even_without_checkbox_state():
    rows = records(name='Use settings')
    rows[0]['role'] = rows[1]['focus']['role'] = 'BUTTON'
    rows[1]['text'] = 'Use settings button'
    assert match(rows, name='Use settings', checked=None) is not None
    assert match(rows, name='button', checked=None) is None


@pytest.mark.parametrize('field,value', [('after', True), ('handle', False), ('target_pid', 0),
    ('nvda_pid', '19'), ('name', ''), ('native_caption', ''), ('checked', 1), ('require_focus', 1)])
def test_ambiguous_or_missing_expected_identity_is_rejected(field, value):
    with pytest.raises(ValueError):
        match(records(), **{field: value})


def support_with(rows):
    def require(condition, message):
        if not condition:
            raise AssertionError(message)
    return SimpleNamespace(read_events=lambda path: rows, require=require,
                           window_pid=lambda native, handle: os.getpid())


def test_wait_boundary_is_not_reset_by_timer_retries_and_times_out():
    rows = [dict(sequence=1)]
    clock = Mock(side_effect=[10, 26])
    observer = probe.OcrSpeechObserver(support_with(rows), Path('synthetic'),
        SimpleNamespace(pid=19, poll=lambda: None), None, {}, clock=clock)
    observer.before_focus(0, 'automatic-focus')
    observer.before_focus(0, 'automatic-focus')
    assert observer.boundaries[(0, 'automatic-focus')] == (1, 10)
    with pytest.raises(AssertionError, match='timed out'):
        observer.wait_for_speech(0, 'automatic-focus', None, checked=False)


def test_incomplete_or_out_of_order_keyboard_journey_cannot_pass():
    observer = probe.OcrSpeechObserver(support_with([]), Path('synthetic'), None, None, {})
    with pytest.raises(AssertionError, match='eight actual speech'):
        observer.complete()
    with pytest.raises(AssertionError, match='out of order'):
        observer.before_key(1, 'toggle', None)


def test_foreign_foreground_is_rejected_before_native_input():
    observer = probe.OcrSpeechObserver(support_with([]), Path('synthetic'), None,
        SimpleNamespace(GetForegroundWindow=lambda: 999), {})
    with pytest.raises(AssertionError, match='owned OCR dialog'):
        observer.before_key(0, 'toggle', SimpleNamespace(GetHandle=lambda: 101))
    assert observer.report['native_key_requests'] == []


def test_button_expected_name_comes_from_visible_label_not_generic_wx_name():
    rows = []
    observer = probe.OcrSpeechObserver(support_with(rows), Path('synthetic'),
        SimpleNamespace(pid=19, poll=lambda: None), None, {})
    observer.before_focus(0, 'use-focus')
    rows.extend(records(name='Застосувати налаштування'))
    rows[0]['process_id'] = rows[1]['focus']['process_id'] = os.getpid()
    rows[0]['role'] = rows[1]['focus']['role'] = 'BUTTON'
    rows[1]['text'] = 'Застосувати налаштування button'
    control = SimpleNamespace(GetHandle=lambda: 101, GetName=lambda: 'button',
                              GetLabelText=lambda: 'Застосувати налаштування')
    assert observer.wait_for_speech(0, 'use-focus', control)
    assert observer.report['speech_assertions'][0]['expected_name'] == 'Застосувати налаштування'


def test_non_windows_cli_reports_not_run_without_loading_owned_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(probe.sys, 'platform', 'linux')
    launch = Mock(side_effect=AssertionError('Must not start Windows or NVDA here'))
    monkeypatch.setattr(probe, 'run', launch)
    path = tmp_path / 'result.json'
    code = probe.main(['--nvda-receipt', str(tmp_path / 'absent.json'),
        '--source-commit', '0' * 40, '--ui-language', 'uk', '--report', str(path)])
    report = json.loads(path.read_text(encoding='utf-8'))
    assert code == 77 and report['status'] == 'NOT_RUN'
    assert report['automated_nvda'] == 'NOT_RUN'
    assert report['application_build'] == report['application_install'] == 'NOT_RUN'
    launch.assert_not_called()


@pytest.mark.parametrize('optional_supplement', [False, True], ids=['no-supplement', 'owned-supplement'])
@pytest.mark.parametrize('scenario_failure', [False, True], ids=['success', 'scenario-failure'])
def test_source_runtime_optional_activation_and_owned_cleanup(
        tmp_path, monkeypatch, optional_supplement, scenario_failure):
    """Exercise the full teardown ordering without executing native acceptance.

    Windows source CI 48312255236 executed both real OCR/NVDA journeys and
    render capture, then failed because the absent optional C++ supplement
    correctly returned None. The same normal source contract must preserve
    an earlier scenario failure and still close any handle actually acquired.
    """
    from carr_library import native_runtime
    order, cleanup = [], []
    failure = RuntimeError('Synthetic native scenario failed before acceptance.')
    activation = SimpleNamespace(close=lambda: order.append('activation-close')) if optional_supplement else None
    monkeypatch.setattr(native_runtime, 'activate_bundled_runtime', lambda: activation)
    support = support_with([])
    support.admit_owned_runtime = lambda *args: ({}, tmp_path, tmp_path / 'nvda.exe')
    support.selected_render_endpoint = lambda receipt: None
    support.application_identity = lambda *args, **kwargs: {}
    support.isolated_product_locations = lambda private: nullcontext()
    support.native_functions = lambda: object()
    support.require_no_nvda = lambda native: None
    support.start_audio_sampler = lambda *args: None
    support.record_capture_boundary = lambda *args: None
    support.module_origins = lambda *args, **kwargs: {}
    support.validate_voice = lambda *args: None
    support.read_events = lambda *args, **kwargs: [dict(kind='observer_stopped', pid=19)]

    def finish(nvda, native, events, report, directory, old, primary, *, sampler=None):
        assert events.is_file()
        cleanup.append(primary)
        order.append('owned-nvda-cleanup')
    support.finish_owned_reader = finish

    class Capture:
        error = None
        packet_count = nonzero_packets = 10
        def __init__(self, path):
            self.path = path
            path.write_bytes(b'Synthetic protocol bytes; not an actual WAV.')
        def __enter__(self):
            return self
        def __exit__(self, *args):
            order.append('render-cleanup')
        def evidence(self):
            return {'synthetic_source_contract': True}
    support.create_render_capture = lambda receipt, path: Capture(path)

    def start(root, profile, log, synth, **kwargs):
        profile.mkdir()
        (profile / 'nvda.ini').write_text('Synthetic source contract profile')
        observer = profile / 'observer.py'
        observer.write_text('# Synthetic source contract observer')
        events = profile / 'events.ndjson'
        events.write_text('{}\n')
        return SimpleNamespace(pid=19), events, {'observer_path': str(observer)}
    research = SimpleNamespace(bind_owned_imports=lambda *args: {}, start_nvda=start)

    def exercise(args, report, *, observer):
        order.append('keyboard-scenario')
        if scenario_failure:
            raise failure
    keyboard = SimpleNamespace(_seed_ci_ocr_environment=lambda env: None, _run_probe=exercise,
        _write_report=lambda *args: order.append('keyboard-report'))
    for helper in (support, research, keyboard):
        helper.__file__ = str(ROOT / 'scripts/windows_nvda_ocr_smoke.py')
    helpers = dict(ocr_owned_nvda_support=support, ocr_owned_nvda_launcher=research,
                   ocr_existing_keyboard_probe=keyboard)
    monkeypatch.setattr(probe, 'load_helper', lambda name, path: helpers[name])
    monkeypatch.setattr(probe, 'OcrSpeechObserver', lambda *args:
                        SimpleNamespace(complete=lambda: order.append('speech-contract')))
    args = SimpleNamespace(nvda_receipt=tmp_path / 'receipt.json', source_commit='0' * 40,
                           ui_language='uk', report=tmp_path / 'result.json')
    report = {'checks': []}
    if scenario_failure:
        with pytest.raises(RuntimeError) as caught:
            probe.run(args, report)
        assert caught.value is failure
        assert cleanup == [failure]
        assert report.get('status') != 'PASS'
    else:
        probe.run(args, report)
        assert cleanup == [None] and report['status'] == 'PASS'
    assert order.count('owned-nvda-cleanup') == order.count('render-cleanup') == 1
    assert order.index('render-cleanup') < order.index('owned-nvda-cleanup')
    assert order.count('activation-close') == int(optional_supplement)
    if optional_supplement:
        assert order.index('owned-nvda-cleanup') < order.index('activation-close') < order.index('keyboard-report')
    assert order[-1] == 'keyboard-report'
