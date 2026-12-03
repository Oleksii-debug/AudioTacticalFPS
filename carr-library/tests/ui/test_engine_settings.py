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
        ('choose', 'register', 'review', 'relocate', 'toggle', 'remove', 'refresh', 'references', 'sapi4', 'close')}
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
    assert len(menu.items) == registered.call_count == 6
    assert [call.args[1].command_id for call in registered.call_args_list] == [
        'engines.local', 'engines.audio_setup', 'engines.ukrainian_setup', 'engines.musicgen_setup',
        'engines.local_model_setup', 'engines.local_model_start',
    ]
    show.assert_not_called()
    action()
    show.assert_called_once_with(frame)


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


@pytest.mark.parametrize('component', [
    'audio', 'ukrainian_voices', 'local_model_setup', 'local_model_start', 'musicgen',
])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_component_menu_passes_current_library_only_to_library_components(tmp_path, monkeypatch, component, language):
    from carr_library.ui import local_component_setup
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path / 'current-library'), report=Mock(),
                            ui_language=language)
    launch = Mock()
    monkeypatch.setattr(local_component_setup, 'launch_component_setup', launch)
    ui.show_component_setup(frame, component)
    expected = {'library_root': frame.library.root} if component in ('ukrainian_voices', 'musicgen') else {}
    if component == 'audio':
        expected['ui_language'] = language
    launch.assert_called_once_with(component, **expected)
    assert frame.report.call_count == 1
    assert ('Opening' if language == 'en' else 'Відкриваємо') in frame.report.call_args.args[0]


@pytest.mark.parametrize('state', ['working', '_closing'])
def test_component_commands_cannot_start_while_working_or_closing(tmp_path, monkeypatch, state):
    from carr_library.ui import local_component_setup
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), report=Mock(), **{state: True})
    launch = Mock()
    monkeypatch.setattr(local_component_setup, 'launch_component_setup', launch)
    ui.show_component_setup(frame, 'local_model_start')
    launch.assert_not_called()


def test_component_launcher_failure_is_reported_in_ukrainian_without_success(tmp_path, monkeypatch):
    from carr_library.ui import local_component_setup
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), report=Mock(), ui_language='uk')
    monkeypatch.setattr(local_component_setup, 'launch_component_setup', Mock(side_effect=ValueError(
        'A local setup helper changed. Repair the application before continuing.')))
    ui.show_component_setup(frame, 'local_model_setup')
    message = frame.report.call_args.args[0]
    assert 'Не вдалося' in message and 'Відновіть програму' in message
    assert 'Opening' not in message and 'Відкриваємо' not in message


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

def moved_music_picker(view, tmp_path, *, result=1, on_show=lambda: None):
    from carr_library.runtime_settings import EngineProfile
    selected = EngineProfile('a' * 32, 'Користувацька назва {raw}', 'musicgen',
                             str(tmp_path / 'old' / 'manifest.json'), 'b' * 64, False)
    view.dialog = object()
    view.profiles = (selected,)
    view.list.SetSelection(0)
    view.wx.ID_OK, view.wx.FD_OPEN, view.wx.FD_FILE_MUST_EXIST = 1, 2, 4
    path = str(tmp_path / 'нове розташування' / 'manifest.json')
    picker = SimpleNamespace(GetPath=Mock(return_value=path), Destroy=Mock())
    def show():
        on_show()
        return result
    picker.ShowModal = show
    view.wx.FileDialog = Mock(return_value=picker)
    view.store.relocate = Mock(return_value=selected)
    return selected, path, picker


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_locate_moved_music_runs_in_shared_worker_with_exact_captured_profile(tmp_path, language):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = language
    selected, path, picker = moved_music_picker(view, tmp_path)
    view.controls()
    assert view.buttons['relocate'].enabled
    view.relocate()
    view.store.relocate.assert_not_called()
    picker.Destroy.assert_called_once()
    assert view.session.busy and not view.buttons['relocate'].enabled
    finish()
    view.store.relocate.assert_called_once_with(selected, path, cancelled=view.session.stopped)
    assert selected.name in view.status.GetValue()
    expected_title = ('Locate the same moved music installation' if language == 'en'
                      else 'Знайти той самий перенесений музичний рушій')
    assert view.wx.FileDialog.call_args.args[1] == expected_title
    assert ('No engine has run.' if language == 'en' else 'Рушій не запускався.') in view.status.GetValue()
    assert not selected.enabled


@pytest.mark.parametrize('change', ['selection', 'library', 'close'])
def test_moved_music_picker_cannot_publish_after_the_user_intent_changes(tmp_path, change):
    view, finish = view_fixture(tmp_path)
    def changed():
        if change == 'selection':
            view.list.SetSelection(-1)
        elif change == 'library':
            view.frame.library = SimpleNamespace(root=tmp_path / 'another-library')
        else:
            view.session.request_close()
    _, _, picker = moved_music_picker(view, tmp_path, on_show=changed)
    view.relocate()
    view.store.relocate.assert_not_called()
    assert not view.session.busy
    picker.Destroy.assert_called_once()


def test_cancelling_moved_music_picker_does_not_touch_registration(tmp_path):
    view, finish = view_fixture(tmp_path)
    selected, _, picker = moved_music_picker(view, tmp_path, result=0)
    view.relocate()
    view.store.relocate.assert_not_called()
    assert view.profiles == (selected,) and not view.session.busy
    picker.Destroy.assert_called_once()


def test_failed_moved_music_verification_keeps_the_original_profile_visible(tmp_path):
    view, finish = view_fixture(tmp_path)
    selected, _, picker = moved_music_picker(view, tmp_path)
    view.store.relocate.side_effect = ValueError('The local model manifest has changed.')
    view.relocate()
    finish()
    assert view.profiles == (selected,)
    assert 'changed' in view.status.GetValue() and 'Updated the location' not in view.status.GetValue()
    picker.Destroy.assert_called_once()


def test_locate_moved_music_is_unavailable_for_a_speech_profile(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.profiles = (profile(),)
    view.list.SetSelection(0)
    view.wx.FileDialog = Mock()
    view.controls()
    assert not view.buttons['relocate'].enabled
    view.relocate()
    view.wx.FileDialog.assert_not_called()
    assert 'saved local music profile' in view.status.GetValue()
