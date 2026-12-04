"""Native profile actions use the existing supervised modal lifecycle."""
from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.ui import engine_settings as ui
from carr_library.ui.transcription_dialog import TranscriptionSession
from tests.ui.test_transcription_dialog import Control, Frame


def view_fixture(tmp_path):
    frame, queue = Frame(tmp_path), deque()
    view = object.__new__(ui.EngineSettingsDialog)
    view.frame, view.store = frame, SimpleNamespace(snapshot=lambda: SimpleNamespace(profiles=(), legacy=False))
    view.reviewed, view.profiles = None, ()
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: queue.append((callback, args)))
    for name in ('list', 'name', 'details', 'status'):
        setattr(view, name, Control(''))
    view.buttons = {name: Control() for name in
        ('choose', 'register', 'review', 'toggle', 'remove', 'refresh', 'references', 'close')}
    view.session = TranscriptionSession(frame, dispatch=view.wx.CallAfter,
        changed=view.controls, report=view.report, close=Mock())
    def finish():
        frame.finish()
        while queue:
            callback, args = queue.popleft()
            callback(*args)
    return view, finish


def profile():
    return SimpleNamespace(id='a' * 32, name='Selected local profile', engine='piper',
                           manifest_path='/reviewed/manifest.json', manifest_sha256='b' * 64, enabled=True)


def test_selecting_another_profile_clears_previous_registration_authority(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.reviewed = object()
    view.profiles = (profile(),)
    view.list.SetSelection(0)
    view.selected()
    assert view.reviewed is None and not view.buttons['register'].enabled
    assert view.name.GetValue() == 'Selected local profile'
    assert 'Selected local profile' in view.details.GetValue()


def test_saving_uses_the_exact_reviewed_manifest_pin_in_the_shared_worker(tmp_path):
    view, finish = view_fixture(tmp_path)
    path = tmp_path / 'installation' / 'manifest.json'
    view.reviewed = SimpleNamespace(manifest=SimpleNamespace(path=path, manifest_sha256='b' * 64))
    view.name.ChangeValue('Reviewed name')
    saved = profile()
    view.store.register = Mock(return_value=saved)
    view.register()
    view.store.register.assert_not_called()
    assert view.session.busy
    finish()
    view.store.register.assert_called_once_with(path, name='Reviewed name',
        expected_sha256='b' * 64, cancelled=view.session.stopped)
    assert view.reviewed is None and 'Registered' in view.status.GetValue()


def test_changed_manifest_error_preserves_registration_review_and_never_reports_success(tmp_path):
    view, finish = view_fixture(tmp_path)
    review = SimpleNamespace(manifest=SimpleNamespace(path=tmp_path / 'manifest.json', manifest_sha256='b' * 64))
    view.reviewed = review
    view.name.ChangeValue('Reviewed name')
    view.store.register = Mock(side_effect=ValueError('The local model manifest has changed.'))
    view.register()
    finish()
    assert view.reviewed is review and not view.session.busy
    assert 'changed' in view.status.GetValue() and 'Registered' not in view.status.GetValue()


def test_close_waits_for_cancelled_verification_before_releasing_modal(tmp_path):
    view, finish = view_fixture(tmp_path)
    result = Mock()
    def verification():
        assert view.session.stopped()
        raise InterruptedError('Stopped inventory verification.')
    view.session.submit('Verifying', verification, result, kind='review')
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    view.close(event)
    event.Veto.assert_called_once()
    assert view.session.busy and not view.session.closed
    finish()
    assert view.session.closed and not view.session.busy
    result.assert_not_called()


def test_profile_settings_menu_is_semantic_idempotent_and_does_not_open_on_install(tmp_path, monkeypatch):
    from carr_library.ui import keyboard_settings
    menu = SimpleNamespace(items=[])
    def append(identifier, caption):
        item = SimpleNamespace(identifier=100 + len(menu.items), caption=caption)
        menu.items.append(item)
        return item
    menu.Append = append
    frame = SimpleNamespace(menu_bar=SimpleNamespace(GetMenuCount=lambda: 1,
        GetMenuLabel=lambda index: '&Tools', GetMenu=lambda index: menu), Bind=Mock())
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_ANY=-1, EVT_MENU=object()))
    registered, show = Mock(), Mock()
    monkeypatch.setattr(keyboard_settings, 'register_menu_command', registered)
    monkeypatch.setattr(ui, 'show_engine_settings', show)
    action = ui.install_engine_settings_actions(frame)
    assert ui.install_engine_settings_actions(frame) is action
    assert len(menu.items) == registered.call_count == 8
    assert [call.args[1].command_id for call in registered.call_args_list] == [
        'engines.local', 'engines.ukrainian_setup', 'engines.local_audio_setup',
        'engines.local_model_setup', 'engines.local_model_start',
        'engines.qwen3_translation_setup', 'engines.qwen3_translation_start',
        'engines.hymt3_translation_setup']
    show.assert_not_called()
    action()
    show.assert_called_once_with(frame)


def test_ukrainian_setup_action_keeps_explicit_native_open_and_localized_outcome(monkeypatch):
    from carr_library import installed_setup
    from carr_library.ui.keyboard_labels import command_label
    from carr_library.ui.command_registry import CommandSpec

    native = Mock(return_value=True)
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    opened = Mock()
    monkeypatch.setattr(installed_setup, 'open_ukrainian_voice_setup', opened)
    spec = CommandSpec('engines.ukrainian_setup', 'Set up Ukrainian voices')
    for language, needle in [('en', 'Opening Ukrainian voice setup'), ('uk', 'Відкриваємо налаштування')]:
        frame = SimpleNamespace(ui_language=language, working=False, _closing=False, report=Mock())
        ui.show_ukrainian_voice_setup(frame)
        assert opened.call_args.args == (native,)
        assert needle in frame.report.call_args.args[0]
        assert 'piper-manifest.json' in frame.report.call_args.args[0]
        assert command_label(language, spec) == (
            'Налаштувати українські голоси' if language == 'uk' else 'Set up Ukrainian voices')
    assert opened.call_count == 2


def test_unavailable_setup_is_explained_without_auto_download_or_registration(monkeypatch):
    from carr_library import installed_setup

    native = Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    opened = Mock(side_effect=installed_setup.SetupUnavailable(installed_setup.NOT_INSTALLED))
    monkeypatch.setattr(installed_setup, 'open_ukrainian_voice_setup', opened)
    frame = SimpleNamespace(ui_language='uk', working=False, _closing=False, report=Mock())
    ui.show_ukrainian_voice_setup(frame)
    assert 'не встановлено' in frame.report.call_args.args[0]
    assert 'Windows' in frame.report.call_args.args[0]
    native.assert_not_called()
    opened.reset_mock()
    frame.working = True
    ui.show_ukrainian_voice_setup(frame)
    assert 'поточну операцію' in frame.report.call_args.args[0]
    frame.working, frame._closing = False, True
    ui.show_ukrainian_voice_setup(frame)
    opened.assert_not_called()


def test_voice_references_use_the_active_library_and_parent_dialog(tmp_path, monkeypatch):
    from carr_library.ui import voice_profiles
    view, finish = view_fixture(tmp_path)
    view.dialog = object()
    show = Mock()
    monkeypatch.setattr(voice_profiles, 'show_voice_profiles', show)
    view.session.submit('Verifying', lambda: (), Mock(), kind='review')
    assert not view.buttons['references'].enabled
    view.references()
    show.assert_not_called()
    finish()
    assert view.buttons['references'].enabled
    view.references()
    show.assert_called_once_with(view.frame, parent=view.dialog)
    view.frame.library = SimpleNamespace(root=tmp_path / 'another-library')
    view.references()
    assert show.call_count == 1


def test_studio_default_pipeline_resolves_music_only_through_local_profiles(tmp_path, monkeypatch):
    from carr_library.audio import production
    from carr_library import runtime_settings
    from carr_library.operations import ResourceBroker
    from carr_library.ui.audio_studio import StudioController
    library = tmp_path / 'library'
    library.mkdir()
    output = tmp_path / 'audio'
    output.mkdir()
    ffmpeg = tmp_path / 'ffmpeg-placeholder'
    ffmpeg.write_text('Never executed in this handler test.', encoding='utf-8')
    expected = object()
    resolver = Mock(return_value=expected)
    monkeypatch.setattr(runtime_settings, 'EngineProfileStore',
                        lambda root: SimpleNamespace(music_manifest=resolver))
    registry = SimpleNamespace(voices=lambda: (), capabilities=lambda: ())
    controller = StudioController(private_root=library, registry=registry, ffmpeg=ffmpeg)
    controller.new('Retained source text.')
    controller.configure(output_dir=output)
    cancelled = lambda: False
    admitted = object()
    admission = Mock(return_value=admitted)
    monkeypatch.setattr(ResourceBroker, 'for_app', admission)
    def render(plan, folder, *, engine, ffmpeg, cancelled, on_status, music_manifest_resolver,
               broker, operation_id):
        assert broker is admitted and operation_id == 'studio:' + controller.project_id
        assert music_manifest_resolver('profiles/' + 'a' * 32 + '.json', 'fluidsynth',
                                       cancelled=cancelled) is expected
        target = folder / 'complete.wav'
        target.write_bytes(b'Owned synthetic handler output; no quality assertion.')
        return {'status': 'complete', 'output': str(target)}
    monkeypatch.setattr(production, 'render_project', render)
    controller.render(cancelled=cancelled)
    admission.assert_called_once_with(library, cancelled=cancelled)
    resolver.assert_called_once_with('profiles/' + 'a' * 32 + '.json', 'fluidsynth', cancelled=cancelled)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action, command, caption, ukrainian_caption, message, ukrainian_message', [
    ('setup', 'engines.local_model_setup', 'Set up local model', 'Налаштувати локальну модель',
     'Opening local model setup.', 'Відкриваємо налаштування локальної моделі.'),
    ('start', 'engines.local_model_start', 'Start local model', 'Запустити локальну модель',
     'Opening local model start.', 'Відкриваємо запуск локальної моделі.'),
])
def test_model_actions_use_fixed_native_handoff_and_localized_command_search(
        monkeypatch, language, action, command, caption, ukrainian_caption, message, ukrainian_message):
    from carr_library import installed_setup
    from carr_library.ui.keyboard_labels import command_label
    from carr_library.ui.command_registry import CommandSpec

    native, opened = Mock(return_value=True), Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    monkeypatch.setattr(installed_setup, 'open_local_model_' + action, opened)
    frame = SimpleNamespace(ui_language=language, working=False, _closing=False, report=Mock())
    getattr(ui, 'show_local_model_' + action)(frame)
    opened.assert_called_once_with(native)
    native.assert_not_called()  # Only the installed admission boundary is substituted here.
    text = frame.report.call_args.args[0]
    assert (ukrainian_message if language == 'uk' else message) in text
    assert ('підтвердьте' if language == 'uk' else 'confirm') in text
    if action == 'setup':
        assert ('окремою' if language == 'uk' else 'separate') in text
    else:
        assert 'qwen-runtime.json' in text
    assert command_label(language, CommandSpec(command, caption)) == (
        ukrainian_caption if language == 'uk' else caption)


@pytest.mark.parametrize('action', ['setup', 'start'])
def test_model_action_keeps_unavailable_busy_and_closing_states_explicit(monkeypatch, action):
    from carr_library import installed_setup

    native = Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    opened = Mock(side_effect=installed_setup.SetupUnavailable(installed_setup.MODEL_NOT_INSTALLED))
    monkeypatch.setattr(installed_setup, 'open_local_model_' + action, opened)
    frame = SimpleNamespace(ui_language='uk', working=False, _closing=False, report=Mock())
    handler = getattr(ui, 'show_local_model_' + action)
    handler(frame)
    assert 'не встановлено' in frame.report.call_args.args[0]
    assert 'Windows' in frame.report.call_args.args[0]
    opened.assert_called_once_with(native)
    native.assert_not_called()
    opened.reset_mock()
    frame.working = True
    handler(frame)
    assert 'поточну операцію' in frame.report.call_args.args[0]
    opened.assert_not_called()
    frame.report.reset_mock()
    frame.working, frame._closing = False, True
    handler(frame)
    opened.assert_not_called()
    frame.report.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_audio_action_has_localized_menu_search_and_explicit_setup_handoff(monkeypatch, language):
    from carr_library import installed_setup
    from carr_library.ui.command_registry import CommandSpec
    from carr_library.ui.keyboard_labels import command_label, matches_command
    from carr_library.ui.menu_localization import localized_action_caption

    native, opened = Mock(return_value=True), Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    monkeypatch.setattr(installed_setup, 'open_local_audio_setup', opened)
    frame = SimpleNamespace(ui_language=language, working=False, _closing=False, report=Mock())
    ui.show_local_audio_setup(frame)
    opened.assert_called_once_with(native)
    native.assert_not_called()  # Installed file admission is tested separately with real files.
    text = frame.report.call_args.args[0]
    assert ('Відкриваємо налаштування локального аудіо.' if language == 'uk'
            else 'Opening local audio setup.') in text
    assert ('підтвердьте завантаження' if language == 'uk' else 'confirm the download') in text
    assert 'ffmpeg.exe' in text
    command = CommandSpec('engines.local_audio_setup', 'Set up local audio')
    caption = 'Налаштувати локальне аудіо' if language == 'uk' else 'Set up local audio'
    assert command_label(language, command) == caption
    assert matches_command(language, command, '', caption)
    assert localized_action_caption('Set up local &audio...') == 'Налаштувати локальне аудіо... (&A)'


def test_audio_action_preserves_unavailable_busy_and_closing_states(monkeypatch):
    from carr_library import installed_setup

    native = Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    opened = Mock(side_effect=installed_setup.SetupUnavailable(installed_setup.AUDIO_NOT_INSTALLED))
    monkeypatch.setattr(installed_setup, 'open_local_audio_setup', opened)
    frame = SimpleNamespace(ui_language='uk', working=False, _closing=False, report=Mock())
    ui.show_local_audio_setup(frame)
    assert 'не встановлено' in frame.report.call_args.args[0] and 'Windows' in frame.report.call_args.args[0]
    opened.assert_called_once_with(native)
    native.assert_not_called()
    opened.reset_mock()
    frame.working = True
    ui.show_local_audio_setup(frame)
    assert 'поточну операцію' in frame.report.call_args.args[0]
    opened.assert_not_called()
    frame.report.reset_mock()
    frame.working, frame._closing = False, True
    ui.show_local_audio_setup(frame)
    opened.assert_not_called()
    frame.report.assert_not_called()



@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action, caption, translated', [
    ('setup', 'Set up Qwen3 translation', 'Налаштувати перекладач Qwen3'),
    ('start', 'Start Qwen3 translation', 'Запустити перекладач Qwen3'),
])
def test_qwen3_actions_are_distinct_localized_fixed_handoffs(monkeypatch, language, action, caption, translated):
    from carr_library import installed_setup
    from carr_library.ui.command_registry import CommandSpec
    from carr_library.ui.keyboard_labels import command_label, matches_command
    native, opened = Mock(return_value=True), Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    monkeypatch.setattr(installed_setup, 'open_local_translation_' + action, opened)
    frame = SimpleNamespace(ui_language=language, working=False, _closing=False, report=Mock())
    getattr(ui, 'show_local_translation_' + action)(frame)
    opened.assert_called_once_with(native)
    native.assert_not_called()
    message = frame.report.call_args.args[0]
    assert 'Qwen3' in message and ('підтвердьте' if language == 'uk' else 'confirm') in message
    if action == 'start':
        assert 'qwen3-runtime.json' in message
    command = CommandSpec('engines.qwen3_translation_' + action, caption)
    expected = translated if language == 'uk' else caption
    assert command_label(language, command) == expected
    assert matches_command(language, command, '', expected)


@pytest.mark.parametrize('action', ['setup', 'start'])
def test_qwen3_handoff_reports_unavailable_and_respects_busy_or_closing(monkeypatch, action):
    from carr_library import installed_setup
    native = Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    opened = Mock(side_effect=installed_setup.SetupUnavailable(installed_setup.QWEN3_NOT_INSTALLED))
    monkeypatch.setattr(installed_setup, 'open_local_translation_' + action, opened)
    frame = SimpleNamespace(ui_language='uk', working=False, _closing=False, report=Mock())
    handler = getattr(ui, 'show_local_translation_' + action)
    handler(frame)
    assert 'не встановлено' in frame.report.call_args.args[0]
    opened.assert_called_once_with(native)
    opened.reset_mock()
    frame.working = True
    handler(frame)
    opened.assert_not_called()
    assert 'поточну операцію' in frame.report.call_args.args[0]
    frame._closing = True
    frame.report.reset_mock()
    handler(frame)
    opened.assert_not_called()
    frame.report.assert_not_called()
    native.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_hymt3_setup_action_has_its_own_native_entry_and_localized_command(monkeypatch, language):
    from carr_library.ui import hymt3_setup_dialog
    from carr_library.ui.command_registry import CommandSpec
    from carr_library.ui.keyboard_labels import command_label, matches_command
    from carr_library.ui.menu_localization import localized_action_caption
    opened = Mock()
    monkeypatch.setattr(hymt3_setup_dialog, 'show_hymt3_setup', opened)
    frame = SimpleNamespace(library=object(), ui_language=language, working=False, _closing=False, report=Mock())

    ui.show_hymt3_translation_setup(frame)

    opened.assert_called_once_with(frame)
    frame.report.assert_not_called()
    spec = CommandSpec('engines.hymt3_translation_setup', 'Set up Hy3 translation')
    caption = 'Налаштувати переклад Hy3' if language == 'uk' else 'Set up Hy3 translation'
    assert command_label(language, spec) == caption
    assert matches_command(language, spec, '', caption)
    assert localized_action_caption('Set up &Hy3 translation...') == 'Налаштувати переклад Hy3... (&H)'


def test_hymt3_setup_action_preserves_existing_work_and_closing_window(monkeypatch):
    from carr_library.ui import hymt3_setup_dialog
    opened = Mock()
    monkeypatch.setattr(hymt3_setup_dialog, 'show_hymt3_setup', opened)
    frame = SimpleNamespace(library=object(), ui_language='uk', working=True, _closing=False, report=Mock())
    ui.show_hymt3_translation_setup(frame)
    opened.assert_not_called()
    assert 'поточну операцію' in frame.report.call_args.args[0]
    frame.working, frame._closing = False, True
    frame.report.reset_mock()
    ui.show_hymt3_translation_setup(frame)
    opened.assert_not_called()
    frame.report.assert_not_called()
    frame._closing, frame.library = False, None
    ui.show_hymt3_translation_setup(frame)
    opened.assert_not_called()
    assert 'Відкрийте бібліотеку' in frame.report.call_args.args[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_hymt3_engine_only_registration_has_truthful_separate_connection_guidance(tmp_path, language):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = language
    path = tmp_path / 'installation' / 'manifest.json'
    view.reviewed = SimpleNamespace(manifest=SimpleNamespace(path=path, manifest_sha256='b' * 64))
    view.name.ChangeValue('Reviewed Hy3 runtime')
    saved = profile()
    saved.engine, saved.name = 'hymt3-draft', 'Reviewed Hy3 runtime'
    view.store.register = Mock(return_value=saved)

    view.register()
    finish()

    message = view.status.GetValue()
    assert saved.name in message and 'Hy3' in message
    assert ('окремо зареєстроване підключення' if language == 'uk'
            else 'separately registered connection') in message
    assert 'Studio' not in message and 'транскрипції' not in message
    view.store.register.assert_called_once_with(path, name='Reviewed Hy3 runtime',
        expected_sha256='b' * 64, cancelled=view.session.stopped)


def test_hymt3_setup_failure_remains_visible_without_an_alternate_handoff(monkeypatch):
    from carr_library.ui import hymt3_setup_dialog
    first = ValueError('Fixed setup inputs are unavailable: original {identity}.')
    opened = Mock(side_effect=first)
    monkeypatch.setattr(hymt3_setup_dialog, 'show_hymt3_setup', opened)
    frame = SimpleNamespace(library=object(), ui_language='en', working=False, _closing=False, report=Mock())

    ui.show_hymt3_translation_setup(frame)

    opened.assert_called_once_with(frame)
    frame.report.assert_called_once_with(str(first))
