"""Evidence-admission and real-handler regressions; not a native NVDA result."""
import ast
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def probe():
    spec = importlib.util.spec_from_file_location('nvda_probe_contract',
                                                 ROOT / 'scripts/windows_nvda_smoke.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def event(**changes):
    row = dict(schema=1, sequence=2, kind='queued_speech', target_pid=1234, nvda_pid=5678,
               text='Нова бібліотека  Назва бібліотеки edit', focus=dict(process_id=1234),
               synthesizer='oneCore')
    row.update(changes)
    return row


def receipt(probe, rows):
    return probe.speech_receipt(rows, after=1, target_pid=1234, nvda_pid=5678,
                                synthesizer='oneCore', text='Назва бібліотеки')


def test_speech_requires_fresh_actual_owned_application_and_nvda(probe):
    row = event()
    assert receipt(probe, [row]) is row


@pytest.mark.parametrize('changes', [
    {'schema': 2}, {'sequence': 1}, {'sequence': True}, {'kind': 'focus'},
    {'target_pid': 9999}, {'nvda_pid': 9999}, {'focus': {'process_id': 9999}},
    {'focus': None}, {'focus': '1234'}, {'text': 'Unrelated application speech'}, {'text': None},
])
def test_foreign_stale_or_non_speech_record_never_qualifies(probe, changes):
    assert receipt(probe, [event(**changes)]) is None


def test_partial_writer_tail_is_not_accepted_until_newline(probe, tmp_path):
    path = tmp_path / 'events.jsonl'
    first = event(sequence=1)
    second = event()
    path.write_bytes((json.dumps(first) + '\n' + json.dumps(second)).encode())
    assert probe.read_events(path) == [first]
    with path.open('ab') as stream:
        stream.write(b'\n')
    assert probe.read_events(path) == [first, second]


@pytest.mark.parametrize('raw', [
    b'{"schema":1,"schema":1,"sequence":1,"target_pid":1234,"nvda_pid":5678}\n',
    b'{"schema":1,"sequence":2,"target_pid":1234,"nvda_pid":5678}\n',
    b'{"schema":1,"sequence":1,"target_pid":true,"nvda_pid":5678}\n',
    b'not-json\n',
])
def test_corrupt_or_duplicate_evidence_is_rejected(probe, tmp_path, raw):
    path = tmp_path / 'events.jsonl'
    path.write_bytes(raw)
    with pytest.raises((AssertionError, ValueError)):
        probe.read_events(path)


def test_duplicate_sequences_are_rejected(probe, tmp_path):
    path = tmp_path / 'events.jsonl'
    line = json.dumps(event(sequence=1)).encode() + b'\n'
    path.write_bytes(line + line)
    with pytest.raises(AssertionError):
        probe.read_events(path)


def test_evidence_has_a_bounded_byte_budget(probe, tmp_path):
    path = tmp_path / 'events.jsonl'
    path.write_bytes(b' ' * (4 * 1024 * 1024 + 1))
    with pytest.raises(AssertionError, match='byte allowance'):
        probe.read_events(path)


def new_library_handler(dialog):
    source = ROOT / 'src/carr_library/ui/desktop_app.py'
    module = ast.parse(source.read_text(encoding='utf-8'))
    frame = next(row for row in module.body if isinstance(row, ast.ClassDef)
                 and row.name == 'DesktopFrame')
    handler = next(row for row in frame.body if isinstance(row, ast.FunctionDef)
                   and row.name == 'new_library')
    namespace = {'__name__': 'carr_library.ui._nvda_handler_contract',
                 '__package__': 'carr_library.ui', 'text_dialog': dialog}
    exec(compile(ast.Module(body=[handler], type_ignores=[]), str(source), 'exec'), namespace)
    return namespace['new_library']


@pytest.mark.parametrize('language,title,name,description', [
    ('en', 'New library', 'Library name', 'Library description (optional)'),
    ('uk', 'Нова бібліотека', 'Назва бібліотеки', 'Опис бібліотеки (необов’язково)'),
])
def test_real_new_library_handler_localizes_prompts_but_preserves_user_values(
        language, title, name, description):
    values = ('Original English & Українська', 'Literal {title} and DOI 10.1234/Example')
    dialog = Mock(side_effect=values)
    frame = SimpleNamespace(ui_language=language, library=Mock(),
                            _open_workspace=Mock(), report=Mock())
    new_library_handler(dialog)(frame, None)
    assert dialog.call_args_list[0].args == (frame, title, name)
    assert dialog.call_args_list[1].args == (frame, title, description)
    assert dialog.call_args_list[1].kwargs == {'multiline': True}
    frame.library.create_workspace.assert_called_once_with(*values)
    frame._open_workspace.assert_called_once_with(frame.library.create_workspace.return_value)
    frame.report.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('answers', [(None,), ('Literal library', None)])
def test_real_new_library_cancellation_does_not_create_workspace(language, answers):
    dialog = Mock(side_effect=answers)
    frame = SimpleNamespace(ui_language=language, library=Mock(),
                            _open_workspace=Mock(), report=Mock())
    new_library_handler(dialog)(frame, None)
    assert dialog.call_count == len(answers)
    frame.library.create_workspace.assert_not_called()
    frame._open_workspace.assert_not_called()
    frame.report.assert_not_called()


def test_runtime_pin_binds_official_bytes_without_shipping_nvda(probe):
    pin = probe.PIN
    assert pin['url'] == (
        'https://github.com/nvaccess/nvda/releases/download/release-2026.3.2/nvda_2026.3.2.exe')
    assert pin['bytes'] == 70215952
    assert pin['sha256'] == 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e'
    assert pin['use'] == 'Temporary private accessibility qualification; not a shipped product dependency.'


@pytest.mark.parametrize('synthesizer', ['espeak', 'oneCore'])
def test_explicit_real_synthesizer_profile_matches_its_actual_runtime(probe, synthesizer):
    profile = probe.nvda_profile(synthesizer)
    assert '\n[speech]\nsynth = ' + synthesizer + '\n' in profile
    actual = dict(version=probe.PIN['version'], target_pid=1234, nvda_pid=5678,
                  synthesizer=synthesizer)
    probe.require_nvda_identity(actual, target_pid=1234, nvda_pid=5678, synthesizer=synthesizer)


@pytest.mark.parametrize('changes', [
    {'synthesizer': 'silence'}, {'synthesizer': 'espeak'}, {'version': 'wrong'},
    {'target_pid': 5678}, {'nvda_pid': 1234}, {'synthesizer': None},
])
def test_real_runtime_fallback_or_other_process_is_still_refused(probe, changes):
    actual = dict(version=probe.PIN['version'], target_pid=1234, nvda_pid=5678,
                  synthesizer='oneCore')
    actual.update(changes)
    with pytest.raises(AssertionError, match='unexpected'):
        probe.require_nvda_identity(actual, target_pid=1234, nvda_pid=5678, synthesizer='oneCore')


@pytest.mark.parametrize('synthesizer', ['silence', 'auto', 'oneCore\n[speech]', None])
def test_mock_silent_or_unselected_synthesizer_is_not_an_acceptance_mode(probe, synthesizer):
    with pytest.raises(AssertionError, match='explicit real'):
        probe.nvda_profile(synthesizer)


@pytest.mark.parametrize('driver', ['silence', 'espeak', 'unselected-driver', None])
def test_startup_identity_does_not_authorize_later_driver_fallback(probe, driver):
    ready = dict(version=probe.PIN['version'], target_pid=1234, nvda_pid=5678,
                 synthesizer='oneCore')
    probe.require_nvda_identity(ready, target_pid=1234, nvda_pid=5678, synthesizer='oneCore')
    assert receipt(probe, [event(synthesizer=driver)]) is None


def test_queued_speech_without_current_driver_identity_never_qualifies(probe):
    row = event()
    row.pop('synthesizer')
    assert receipt(probe, [row]) is None


@pytest.mark.parametrize('driver', ['espeak', 'oneCore'])
def test_queued_speech_matches_the_explicit_selected_real_driver(probe, driver):
    row = event(synthesizer=driver)
    assert probe.speech_receipt([row], after=1, target_pid=1234, nvda_pid=5678,
                                synthesizer=driver, text='Назва бібліотеки') is row


def test_passive_observer_records_actual_driver_for_each_event():
    source = ROOT / 'scripts/nvda_speech_observer.py'
    module = ast.parse(source.read_text(encoding='utf-8'))
    plugin = next(row for row in module.body if isinstance(row, ast.ClassDef)
                  and row.name == 'GlobalPlugin')
    handler = next(row for row in plugin.body if isinstance(row, ast.FunctionDef)
                   and row.name == '_speech')
    actual = SimpleNamespace(name='oneCore')
    lookup = Mock(side_effect=lambda: actual)
    focus = dict(process_id=1234)
    namespace = {
        'api': SimpleNamespace(getFocusObject=lambda: object()),
        'synthDriverHandler': SimpleNamespace(getSynth=lookup),
    }
    exec(compile(ast.Module(body=[handler], type_ignores=[]), str(source), 'exec'), namespace)
    observer = SimpleNamespace(_focus=lambda obj: focus, _record=Mock())
    for driver in ('oneCore', 'espeak', 'silence', None):
        actual = None if driver is None else SimpleNamespace(name=driver)
        namespace['_speech'](observer, speechSequence=['Synthetic', 'focus label'])
        assert observer._record.call_args.kwargs == {
            'text': 'Synthetic focus label', 'focus': focus, 'synthesizer': driver}
    assert lookup.call_count == 4
