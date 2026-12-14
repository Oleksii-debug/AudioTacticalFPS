"""Native profile actions use the existing supervised modal lifecycle."""
from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.ui import engine_settings as ui
from carr_library.ui.transcription_dialog import TranscriptionSession
from tests.ui.test_transcription_dialog import Control as TranscriptionControl, Frame


class Control(TranscriptionControl):
    def HasFocus(self):
        return False


def view_fixture(tmp_path):
    frame, queue = Frame(tmp_path), deque()
    view = object.__new__(ui.EngineSettingsDialog)
    view.frame, view.store = frame, SimpleNamespace(snapshot=lambda: SimpleNamespace(profiles=(), legacy=False))
    view.reviewed, view.profiles = None, ()
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: queue.append((callback, args)))
    for name in ('list', 'name', 'details', 'status'):
        setattr(view, name, Control(''))
    view.buttons = {name: Control() for name in
        ('choose', 'register', 'review', 'toggle', 'remove', 'refresh', 'references', 'sapi4', 'close')}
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
    assert len(menu.items) == registered.call_count == 10
    assert [call.args[1].command_id for call in registered.call_args_list] == [
        'engines.local', 'engines.ukrainian_setup', 'engines.local_audio_setup',
        'engines.local_model_setup', 'engines.local_model_start',
        'engines.research_model_setup', 'engines.research_model_start',
        'engines.local_translator_setup', 'engines.local_translator_start', 'engines.cpu_voice_setup']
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
@pytest.mark.parametrize('action, caption, uk_caption', [
    ('setup', 'Set up local translator', 'Налаштувати локальний перекладач'),
    ('start', 'Start local translator', 'Запустити локальний перекладач'),
])
def test_translator_actions_keep_native_handoff_and_localized_search(
        monkeypatch, language, action, caption, uk_caption):
    from carr_library import installed_setup
    from carr_library.ui.command_registry import CommandSpec
    from carr_library.ui.keyboard_labels import command_label, matches_command
    from carr_library.ui.menu_localization import localized_action_caption

    native, opened = Mock(return_value=True), Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    monkeypatch.setattr(installed_setup, 'open_local_translator_' + action, opened)
    frame = SimpleNamespace(ui_language=language, working=False, _closing=False, report=Mock())
    getattr(ui, 'show_local_translator_' + action)(frame)
    opened.assert_called_once_with(native)
    native.assert_not_called()  # Only the final installed admission boundary is substituted.
    status = frame.report.call_args.args[0]
    assert ('перекладача' if language == 'uk' else 'translator') in status
    assert ('підтвердьте' if language == 'uk' else 'confirm') in status
    if action == 'setup':
        assert 'Hy-MT3' in status and ('окремою' if language == 'uk' else 'separate') in status
    else:
        assert 'local-translator-runtime.json' in status and 'Hy-MT3' in status
    spec = CommandSpec('engines.local_translator_' + action, caption)
    assert command_label(language, spec) == (uk_caption if language == 'uk' else caption)
    assert matches_command(language, spec, '', uk_caption if language == 'uk' else caption)
    assert localized_action_caption(caption + '...') == uk_caption + '...'


@pytest.mark.parametrize('action', ['setup', 'start'])
def test_translator_actions_keep_unavailable_busy_and_close_refusal(monkeypatch, action):
    from carr_library import installed_setup

    native = Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    opened = Mock(side_effect=installed_setup.SetupUnavailable(installed_setup.TRANSLATOR_NOT_INSTALLED))
    monkeypatch.setattr(installed_setup, 'open_local_translator_' + action, opened)
    frame = SimpleNamespace(ui_language='uk', working=False, _closing=False, report=Mock())
    handler = getattr(ui, 'show_local_translator_' + action)
    handler(frame)
    assert 'не встановлено' in frame.report.call_args.args[0]
    opened.assert_called_once_with(native)
    native.assert_not_called()
    opened.reset_mock()
    frame.working = True
    handler(frame)
    opened.assert_not_called()
    assert 'поточну операцію' in frame.report.call_args.args[0]
    frame.report.reset_mock()
    frame.working, frame._closing = False, True
    handler(frame)
    opened.assert_not_called()
    frame.report.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cpu_voice_setup_has_localized_native_handoff_and_command_search(monkeypatch, language):
    from carr_library import installed_setup
    from carr_library.ui.command_registry import CommandSpec
    from carr_library.ui.keyboard_labels import command_label, matches_command
    from carr_library.ui.menu_localization import localized_action_caption

    native, opened = Mock(return_value=True), Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    monkeypatch.setattr(installed_setup, 'open_cpu_voice_setup', opened)
    frame = SimpleNamespace(ui_language=language, working=False, _closing=False, report=Mock())
    ui.show_cpu_voice_setup(frame)
    opened.assert_called_once_with(native)
    native.assert_not_called()  # Real file and installation admission has separate coverage.
    status = frame.report.call_args.args[0]
    assert ('Підтвердьте' if language == 'uk' else 'Confirm') in status
    assert ('нову зовнішню папку' if language == 'uk' else 'new external folder') in status
    assert ('профіль в Аудіостудії' if language == 'uk' else 'profile in Audio Studio') in status
    spec = CommandSpec('engines.cpu_voice_setup', 'Set up CPU voice cloning')
    caption = 'Налаштувати клонування голосу на CPU' if language == 'uk' else 'Set up CPU voice cloning'
    assert command_label(language, spec) == caption
    assert matches_command(language, spec, '', caption)
    assert localized_action_caption('Set up CPU &voice cloning...') == 'Налаштувати клонування голосу на CPU... (&V)'


def test_cpu_voice_setup_keeps_unavailable_busy_and_closing_states(monkeypatch):
    from carr_library import installed_setup

    native = Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    opened = Mock(side_effect=installed_setup.SetupUnavailable(installed_setup.CPU_VOICE_NOT_INSTALLED))
    monkeypatch.setattr(installed_setup, 'open_cpu_voice_setup', opened)
    frame = SimpleNamespace(ui_language='uk', working=False, _closing=False, report=Mock())
    ui.show_cpu_voice_setup(frame)
    assert 'не встановлено' in frame.report.call_args.args[0]
    opened.assert_called_once_with(native)
    native.assert_not_called()
    opened.reset_mock()
    frame.working = True
    ui.show_cpu_voice_setup(frame)
    opened.assert_not_called()
    assert 'поточну операцію' in frame.report.call_args.args[0]
    frame.report.reset_mock()
    frame.working, frame._closing = False, True
    ui.show_cpu_voice_setup(frame)
    opened.assert_not_called()
    frame.report.assert_not_called()


def test_sapi4_setup_is_explicit_and_reuses_current_store(tmp_path, monkeypatch):
    from carr_library.ui import sapi4_setup
    view, finish = view_fixture(tmp_path)
    view.dialog = object()
    show = Mock()
    monkeypatch.setattr(sapi4_setup, 'show_sapi4_setup', show)
    view.refresh()
    show.assert_not_called()
    view.sapi4()
    show.assert_called_once_with(view.frame, parent=view.dialog, store=view.store)
    view.session.busy = True
    view.sapi4()
    assert show.call_count == 1


def test_tools_transcription_mnemonic_is_not_claimed_by_translator_setup(monkeypatch):
    """The two ordinary installers must not compete for the same Tools access key."""
    import re
    from carr_library.ui import keyboard_settings, transcription_dialog
    from carr_library.ui.menu_localization import localized_action_caption

    menu = SimpleNamespace(items=[])

    def append(identifier, caption):
        item = SimpleNamespace(identifier=100 + len(menu.items), caption=caption)
        menu.items.append(item)
        return item

    menu.Append = append
    frame = SimpleNamespace(ui_language='en', menu_bar=SimpleNamespace(
        GetMenuCount=lambda: 1, GetMenuLabel=lambda index: '&Tools',
        GetMenu=lambda index: menu), Bind=Mock())
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_ANY=-1, EVT_MENU=object()))
    registered = Mock()
    monkeypatch.setattr(keyboard_settings, 'register_menu_command', registered)
    setup = Mock()
    monkeypatch.setattr(ui, 'show_local_translator_setup', setup)

    ui.install_engine_settings_actions(frame)
    transcription_dialog.install_transcription_actions(frame)
    rows = {call.args[1].command_id: call.args[2] for call in registered.call_args_list}
    assert len(rows) == len(menu.items) == 11
    assert rows['engines.local_translator_setup'].caption == 'Set up local translator...'
    assert rows['engines.local_translator_start'].caption == 'Start local trans&lator...'
    assert rows['transcription.local'].caption == 'Local speech &transcription...'
    for translate in (lambda caption: caption, localized_action_caption):
        labels = {command: translate(item.caption) for command, item in rows.items()}
        assert [command for command, caption in labels.items()
                if re.search(r'(?<!&)&[Tt](?!&)', caption)] == ['transcription.local']
    assert localized_action_caption(rows['engines.local_translator_setup'].caption) == (
        'Налаштувати локальний перекладач...')
    bound = [call.args[1] for call in frame.Bind.call_args_list
             if call.args[2] is rows['engines.local_translator_setup']]
    assert len(bound) == 1
    setup.assert_not_called()
    event = object()
    bound[0](event)
    setup.assert_called_once_with(frame, event)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action,caption,ukrainian_caption', [
    ('setup', 'Set up local research model', 'Налаштувати локальну дослідницьку модель'),
    ('start', 'Start local research model', 'Запустити локальну дослідницьку модель'),
])
def test_research_model_commands_localize_search_and_explicit_handoff(
        monkeypatch, language, action, caption, ukrainian_caption):
    from carr_library import installed_setup
    from carr_library.ui.keyboard_labels import command_label, matches_command
    from carr_library.ui.command_registry import CommandSpec
    native, opened = Mock(return_value=True), Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    monkeypatch.setattr(installed_setup, 'open_local_research_model_' + action, opened)
    frame = SimpleNamespace(ui_language=language, working=False, _closing=False, report=Mock())
    getattr(ui, 'show_local_research_model_' + action)(frame)
    opened.assert_called_once_with(native)
    native.assert_not_called()
    message = frame.report.call_args.args[0]
    assert ('підтвердьте' if language == 'uk' else 'confirm') in message
    if action == 'setup':
        assert ('Локальні дослідження (Qwen3)' if language == 'uk' else 'Local research (Qwen3)') in message
    else:
        assert 'research-model-runtime.json' in message
        assert ('зупинити сервер' if language == 'uk' else 'stop the server') in message
    spec = CommandSpec('engines.research_model_' + action, caption)
    assert command_label(language, spec) == (ukrainian_caption if language == 'uk' else caption)
    assert matches_command(language, spec, '', 'дослідницьку')


@pytest.mark.parametrize('action', ['setup', 'start'])
def test_research_model_commands_preserve_unavailable_busy_and_close_refusal(monkeypatch, action):
    from carr_library import installed_setup
    native = Mock()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(LaunchDefaultApplication=native))
    opened = Mock(side_effect=installed_setup.SetupUnavailable(installed_setup.RESEARCH_NOT_INSTALLED))
    monkeypatch.setattr(installed_setup, 'open_local_research_model_' + action, opened)
    frame = SimpleNamespace(ui_language='uk', working=False, _closing=False, report=Mock())
    handler = getattr(ui, 'show_local_research_model_' + action)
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
