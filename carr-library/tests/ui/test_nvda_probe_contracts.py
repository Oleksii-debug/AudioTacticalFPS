"""Evidence-admission and real-handler regressions; not a native NVDA result."""
import ast
import importlib.util
import json
import sys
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


def menu_wrapper(command_ids):
    return SimpleNamespace(GetMenuItems=lambda: [
        SimpleNamespace(GetId=lambda identifier=identifier: identifier,
                        IsSeparator=lambda identifier=identifier: identifier is None)
        for identifier in command_ids])


def test_native_academic_events_accept_new_wrappers_with_the_same_complete_commands(probe):
    source = menu_wrapper((101, None, 205, 309))
    observed = menu_wrapper((101, None, 205, 309))
    assert source != observed
    assert probe.native_menu_matches(source, (101, 205, 309))
    assert probe.native_menu_matches(observed, (101, 205, 309))


@pytest.mark.parametrize('observed,expected', [
    (None, (101, 205, 309)), ((101, 205, 310), (101, 205, 309)),
    ((205, 101, 309), (101, 205, 309)), ((101, 205), (101, 205, 309)),
    ((101, 205, 309, 401), (101, 205, 309)), ((101, 101), (101, 101)),
    ((), ()), (tuple(range(65)), tuple(range(65))),
])
def test_native_academic_events_reject_foreign_incomplete_or_ambiguous_menus(probe, observed, expected):
    event_menu = None if observed is None else menu_wrapper(observed)
    assert not probe.native_menu_matches(event_menu, expected)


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
    from types import MethodType
    source = ROOT / 'src/carr_library/ui/desktop_app.py'
    module = ast.parse(source.read_text(encoding='utf-8'))
    frame = next(row for row in module.body if isinstance(row, ast.ClassDef)
                 and row.name == 'DesktopFrame')
    helper_names = {'_library_text', '_library_context', '_require_library_context', '_return_library_focus'}
    handlers = [row for row in frame.body if isinstance(row, ast.FunctionDef)
                and row.name in helper_names | {'new_library'}]
    namespace = {'__name__': 'carr_library.ui._nvda_handler_contract',
                 '__package__': 'carr_library.ui', 'text_dialog': dialog}
    exec(compile(ast.Module(body=handlers, type_ignores=[]), str(source), 'exec'), namespace)
    def invoke(value, event):
        for name in helper_names:
            setattr(value, name, MethodType(namespace[name], value))
        return namespace['new_library'](value, event)
    return invoke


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


@pytest.fixture
def app_startup(tmp_path):
    """Portable admission fixture; native Windows ownership is a separate gate."""
    from carr_library.audio.windows_job import JobProcess

    process = JobProcess.__new__(JobProcess)
    process.pid = 2056  # The real failed da6 launcher's observed role.
    process.args = ['owned-python.exe']
    process._job = 9001
    process._members = {}
    process._verified_members = set()
    process._process_ids = Mock(return_value=(2056, 4340))
    process.poll = Mock(return_value=None)
    def belongs(handle, job, output):
        assert job == process._job
        output._obj.value = 1
        return 1
    process._api = SimpleNamespace(
        OpenProcess=Mock(side_effect=lambda access, inherited, pid: pid + 10000),
        IsProcessInJob=Mock(side_effect=belongs),
        WaitForSingleObject=Mock(return_value=0x102),
        TerminateProcess=Mock(), TerminateJobObject=Mock(), CloseHandle=Mock())
    value = dict(schema=1, kind='app_ready', app_pid=4340, source_commit='a' * 40,
                 child_root=str(tmp_path.resolve()),
                 python=str(Path(sys.executable).resolve(strict=True)))
    path = tmp_path / 'app-identity.json'
    path.write_text(json.dumps(value), encoding='utf-8')
    return process, path, value


def bind_app(probe, startup):
    process, path, _ = startup
    return probe.owned_app_identity(process, path, source_commit='a' * 40, child_root=path.parent)


def test_observer_uses_the_actual_owned_interpreter_not_its_venv_launcher(probe, app_startup):
    process, _, _ = app_startup
    assert bind_app(probe, app_startup) == 4340 != process.pid
    assert set(process._members) == {2056, 4340}
    process._api.IsProcessInJob.assert_called_once()
    assert process._api.IsProcessInJob.call_args.args[:2] == (14340, process._job)
    process._api.WaitForSingleObject.assert_called_once_with(14340, 0)
    process._api.TerminateProcess.assert_not_called()
    process._api.TerminateJobObject.assert_not_called()
    process._api.CloseHandle.assert_not_called()  # The existing owner retains identity until cleanup.


def test_a_direct_interpreter_may_be_its_owned_launcher(probe, app_startup):
    process, path, value = app_startup
    value['app_pid'] = process.pid
    path.write_text(json.dumps(value), encoding='utf-8')
    assert bind_app(probe, app_startup) == process.pid


@pytest.mark.parametrize('changes', [
    {'app_pid': True}, {'app_pid': 0}, {'app_pid': -1}, {'app_pid': 0x100000000},
    {'app_pid': '4340'}, {'schema': True}, {'kind': 'observer_ready'},
    {'source_commit': 'b' * 40}, {'child_root': 'another-owner'}, {'python': 'foreign-python'},
])
def test_app_startup_rejects_unbound_or_malformed_identity_before_native_lookup(
        probe, app_startup, changes):
    process, path, value = app_startup
    value.update(changes)
    path.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(AssertionError, match='startup identity'):
        bind_app(probe, app_startup)
    process._process_ids.assert_not_called()


@pytest.mark.parametrize('problem', ['foreign-pid', 'recycled-pid', 'membership-query', 'exited-child'])
def test_recorded_pid_needs_a_retained_live_member_of_the_exact_native_job(
        probe, app_startup, problem):
    process, _, _ = app_startup
    if problem == 'foreign-pid':
        process._process_ids.return_value = (2056,)
    elif problem == 'recycled-pid':
        def foreign(handle, job, output):
            output._obj.value = 0
            return 1
        process._api.IsProcessInJob.side_effect = foreign
    elif problem == 'membership-query':
        process._api.IsProcessInJob.side_effect = None
        process._api.IsProcessInJob.return_value = 0
    else:
        process._api.WaitForSingleObject.return_value = 0
    with pytest.raises(AssertionError, match='owned job'):
        bind_app(probe, app_startup)
    process._api.TerminateProcess.assert_not_called()
    process._api.TerminateJobObject.assert_not_called()


def test_launcher_exit_cannot_authorize_a_later_pid_report(probe, app_startup):
    process, _, _ = app_startup
    process.poll.return_value = 0
    with pytest.raises(AssertionError, match='live privately owned'):
        bind_app(probe, app_startup)
    process._process_ids.assert_not_called()


def test_app_identity_requires_the_actual_job_owner_type(probe, app_startup):
    process, path, value = app_startup
    foreign = SimpleNamespace(**vars(process))
    with pytest.raises(AssertionError, match='privately owned'):
        bind_app(probe, (foreign, path, value))
    process._process_ids.assert_not_called()


@pytest.mark.parametrize('raw', [
    b' ' * 16385,
    b'{"schema":1,"schema":1}',
])
def test_app_startup_record_is_bounded_and_rejects_duplicate_fields(probe, app_startup, raw):
    process, path, _ = app_startup
    path.write_bytes(raw)
    with pytest.raises((AssertionError, ValueError)):
        bind_app(probe, app_startup)
    process._process_ids.assert_not_called()


def test_startup_publication_exposes_only_the_complete_private_record(probe, tmp_path):
    path = tmp_path / 'start.json'
    value = dict(app_pid=4340, nvda_pid=1680)
    probe.publish_startup(path, value)
    assert json.loads(path.read_bytes()) == value
    assert list(tmp_path.iterdir()) == [path]


def test_actual_owned_app_launch_prefix_uses_utf8_for_redirected_diagnostics(
        probe, tmp_path, monkeypatch):
    """Run only the real isolated Python prefix with a harmless script.

    The target script is substituted before the real owned-process launcher.
    No NVDA or desktop application is started by this source regression.
    """
    from carr_library.audio import capture_process

    monkeypatch.setenv('PYTHONUTF8', '0')
    monkeypatch.setenv('LC_ALL', 'C.UTF-8')
    diagnostic = tmp_path / 'utf8_diagnostics.py'
    diagnostic.write_text(
        "import sys\n"
        "assert sys.flags.isolated == 1 and sys.flags.utf8_mode == 1\n"
        "assert sys.stdout.encoding.lower().replace('_', '-') == 'utf-8'\n"
        "assert sys.stderr.encoding.lower().replace('_', '-') == 'utf-8'\n"
        "print('Синтетичний звіт NVDA — UTF-8.', flush=True)\n"
        "print('Синтетична діагностика — UTF-8.', file=sys.stderr, flush=True)\n",
        encoding='utf-8', newline='\n')
    actual_start = capture_process.start_owned_process
    exits = []

    class CapturedLaunch(Exception):
        pass

    def selected_launch(command, **options):
        script_index = command.index(str(Path(probe.__file__).resolve()))
        child = actual_start([*command[:script_index], str(diagnostic)], **options)
        try:
            exits.append(child.wait(timeout=10))
        finally:
            capture_process.stop_owned_process(child)
        raise CapturedLaunch

    monkeypatch.setattr(capture_process, 'start_owned_process', selected_launch)
    args = SimpleNamespace(source_commit='f' * 40, synthesizer='oneCore')
    with pytest.raises(CapturedLaunch):
        probe.run_language(args, tmp_path, 'uk')
    assert exits == [0]
    assert (tmp_path / 'uk/app-process.log').read_bytes().decode('utf-8').splitlines() == [
        'Синтетичний звіт NVDA — UTF-8.', 'Синтетична діагностика — UTF-8.']
