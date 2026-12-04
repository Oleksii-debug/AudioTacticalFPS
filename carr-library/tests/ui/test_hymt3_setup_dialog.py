"""Actual Hy3 setup construction/handlers with inert native widgets and service.

Real local folders and the unchanged TranscriptionSession own these contracts.
No fixed model, network, native engine or installed registration is simulated
as accepted by this UI-only seam.
"""
from collections import deque
from pathlib import Path
import sys
from threading import Event, Thread
from types import ModuleType, SimpleNamespace as N
from unittest.mock import Mock

import pytest

from carr_library.ui import hymt3_setup_dialog as ui
from tests.ui.test_transcription_dialog import Frame


class Backend:
    def __init__(self, root, parent, notices):
        self.root, self.parent, self.notices = root, parent, notices
        self.plans, self.calls = [], []
        self.behavior = self.result_edit = None
        self.values = dict(model='Fixed model identity', runtime='Fixed CPU runtime',
            license='Original fixed notices', download_bytes=8_700_000_000,
            min_memory_bytes=9 * 1024**3, cpu_slots=2,
            notice_directory=str(notices), default_output=str(parent / 'hymt3'))

    def plan(self, root):
        self.plans.append(root)
        assert root == self.root
        return dict(self.values)

    def prepare(self, output, *, library_root, name, accept_licenses, cancelled, progress):
        self.calls.append(N(output=output, library_root=library_root, name=name,
                            accept_licenses=accept_licenses, cancelled=cancelled, progress=progress))
        assert library_root == self.root and accept_licenses is True
        if self.behavior is not None:
            return self.behavior(output, name, cancelled, progress)
        assert not cancelled()
        output.mkdir()
        manifest = output / 'hymt3-manifest.json'
        manifest.write_text('{"inert_ui_fixture": true}\n', encoding='utf-8')
        result = dict(runtime_profile_id='a' * 32, provider_profile_id='a' * 32,
                      manifest_path=str(manifest), manifest_sha256='b' * 64,
                      name=name, quality='MACHINE_DRAFT_REQUIRES_REVIEW')
        if self.result_edit is not None:
            self.result_edit(result, output)
        return result


@pytest.fixture
def environment(tmp_path, monkeypatch):
    base = tmp_path.resolve(strict=True)
    root, parent, notices = (base / name for name in ('library', 'models', 'notices'))
    for path in (root, parent, notices):
        path.mkdir()
    (notices / 'LICENSE.txt').write_text('Exact inert source-test notice.\n', encoding='utf-8')
    backend, frame, queue, widgets = Backend(root, parent, notices), Frame(root), deque(), []
    frame.selected_translation = object()
    frame.report = Mock()
    wx = ModuleType('wx')
    for index, name in enumerate((
            'DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL', 'ALL', 'EXPAND',
            'TE_MULTILINE', 'TE_READONLY', 'ID_CLOSE', 'ID_ANY', 'ID_OK', 'ID_CANCEL',
            'EVT_BUTTON', 'EVT_CLOSE', 'DD_DIR_MUST_EXIST')):
        setattr(wx, name, 1 << index)
    wx.picker_result, wx.picker_path, wx.picker_hook = wx.ID_CANCEL, str(parent), None
    wx.LaunchDefaultApplication = Mock(return_value=True)
    wx.CallAfter = lambda callback, *args: queue.append((callback, args))

    class Widget:
        def __init__(self, *args, **kwargs):
            self.parent = args[0] if args else None
            self.value = kwargs.get('value', '')
            self.label = kwargs.get('label', '')
            self.title = kwargs.get('title', '')
            self.name, self.enabled, self.destroyed, self.ended = '', True, False, False
            self.bindings = {}
            widgets.append(self)
        def SetName(self, value): self.name = value
        def GetParent(self): return self.parent
        def SetMaxLength(self, value): self.maximum = value
        def Add(self, *args): pass
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): self.escape_id = value
        def SetInsertionPoint(self, value): pass
        def Enable(self, value): self.enabled = value
        def Bind(self, event, callback): self.bindings[event] = callback
        def GetValue(self): return self.value
        def SetValue(self, value): self.value = value
        ChangeValue = SetValue
        def IsModal(self): return not self.ended
        def EndModal(self, value): self.ended = True
        def Destroy(self): self.destroyed = True
        def ShowModal(self): return wx.ID_CLOSE

    class Picker(Widget):
        def ShowModal(self):
            if wx.picker_hook is not None:
                wx.picker_hook()
            return wx.picker_result
        def GetPath(self): return wx.picker_path

    for name in ('Dialog', 'TextCtrl', 'StaticText', 'BoxSizer', 'WrapSizer', 'CheckBox', 'Button'):
        setattr(wx, name, Widget)
    wx.DirDialog = Picker
    monkeypatch.setitem(sys.modules, 'wx', wx)

    def pump():
        while queue:
            callback, args = queue.popleft()
            callback(*args)

    def open_view(language='en'):
        frame.ui_language = language
        return ui.HyMT3SetupDialog(frame, service=backend)

    def finish():
        frame.finish()
        pump()

    return N(root=root, parent=parent, notices=notices, base=base, backend=backend,
             frame=frame, wx=wx, widgets=widgets, pump=pump, open=open_view, finish=finish)


def click(view, key):
    button = view.buttons[key]
    assert button.enabled, key
    button.bindings[view.wx.EVT_BUTTON](None)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_full_dialog_localizes_consent_and_fixed_facts_without_preparation(environment, language):
    env = environment
    view = env.open(language)
    assert view.dialog.title == ('Налаштування перекладу Hy3' if language == 'uk' else 'Set up Hy3 translation')
    assert view.consent.GetValue() is False
    assert 'Fixed model identity' in view.details.GetValue()
    assert 'Fixed CPU runtime' in view.details.GetValue()
    assert '8700000000' in view.details.GetValue()
    assert ('не вимірює вільну' if language == 'uk' else 'does not measure free') in view.details.GetValue()
    assert ('Перевіряйте кожний' if language == 'uk' else 'Review each result') in view.details.GetValue()
    assert view.parent.GetValue() == str(env.parent) and view.folder.GetValue() == 'hymt3'
    assert view.dialog.escape_id == env.wx.ID_CLOSE
    assert env.backend.plans == [env.root] and not env.backend.calls and not env.frame.calls
    env.wx.LaunchDefaultApplication.assert_not_called()
    assert view.buttons['prepare'].enabled and not view.buttons['stop'].enabled


@pytest.mark.parametrize('consent', [False, 1, 'true'])
def test_prepare_requires_explicit_boolean_licence_and_review_acknowledgement(environment, consent):
    env, view = environment, environment.open()
    view.consent.SetValue(consent)
    click(view, 'prepare')
    assert not env.frame.calls and not env.backend.calls
    assert 'Read and accept' in view.status.GetValue()
    assert not (env.parent / 'hymt3').exists()


def test_actual_shared_worker_captures_folder_name_consent_and_keeps_current_selection(environment):
    env, view = environment, environment.open()
    selected = env.frame.selected_translation
    view.consent.SetValue(True)
    view.folder.SetValue('chosen-model')
    view.name.SetValue('  My Hy3 profile  ')
    click(view, 'prepare')
    assert view.session.busy and env.frame.working and not env.backend.calls
    assert not view.folder.enabled and not view.name.enabled and not view.buttons['prepare'].enabled
    assert view.buttons['stop'].enabled
    # The captured operation does not reread widgets from its worker.
    view.folder.SetValue('later-widget-value')
    view.name.SetValue('later widget name')
    view.prepare()
    assert len(env.frame.calls) == 1

    env.finish()

    assert len(env.backend.calls) == 1
    call = env.backend.calls[0]
    assert call.output == env.parent / 'chosen-model' and call.library_root == env.root
    assert call.name == 'My Hy3 profile' and call.accept_licenses is True
    assert not view.session.busy and not env.frame.working
    assert 'Registered My Hy3 profile.' in view.status.GetValue()
    assert 'explicitly choose' in view.status.GetValue() and 'Review/edit reading copy' in view.status.GetValue()
    assert env.frame.selected_translation is selected
    assert not (env.parent / 'later-widget-value').exists()


@pytest.mark.parametrize('kind', ['directory', 'file'])
def test_existing_destination_is_refused_and_original_contents_survive(environment, kind):
    env, view = environment, environment.open()
    target = env.parent / 'hymt3'
    if kind == 'directory':
        target.mkdir()
        original = target / 'keep.bin'
    else:
        original = target
    original.write_bytes(b'Existing content is never replaced.')
    view.consent.SetValue(True)
    click(view, 'prepare')
    assert not env.frame.calls and not env.backend.calls
    assert original.read_bytes() == b'Existing content is never replaced.'
    assert 'already exists' in view.status.GetValue()


@pytest.mark.parametrize('folder', ['..', 'NUL', 'name:stream', 'models/sub'])
def test_invalid_portable_folder_is_refused_before_service(environment, folder):
    env, view = environment, environment.open()
    view.consent.SetValue(True)
    view.folder.SetValue(folder)
    click(view, 'prepare')
    assert not env.frame.calls and not env.backend.calls


def test_library_nested_destination_is_not_admitted(environment):
    env, view = environment, environment.open()
    view.consent.SetValue(True)
    view.parent.SetValue(str(env.root))
    click(view, 'prepare')
    assert not env.frame.calls and not env.backend.calls
    assert 'separate from the library' in view.status.GetValue()
    assert not (env.root / 'hymt3').exists()


def test_parent_picker_cancel_and_changed_library_do_not_replace_captured_selection(environment):
    env, view = environment, environment.open()
    old = view.parent.GetValue()
    env.wx.picker_result = env.wx.ID_CANCEL
    click(view, 'folder')
    assert view.parent.GetValue() == old
    other = env.base / 'another-parent'
    other.mkdir()
    env.wx.picker_result, env.wx.picker_path = env.wx.ID_OK, str(other)
    env.wx.picker_hook = lambda: setattr(env.frame, 'library', N(root=env.root))
    click(view, 'folder')
    assert view.parent.GetValue() == old and not env.backend.calls
    assert all(widget.destroyed for widget in env.widgets if isinstance(widget, env.wx.DirDialog))


def test_notice_open_is_explicit_and_replaced_directory_also_blocks_preparation(environment):
    env, view = environment, environment.open()
    env.wx.LaunchDefaultApplication.assert_not_called()
    click(view, 'notices')
    env.wx.LaunchDefaultApplication.assert_called_once_with(str(env.notices))
    env.notices.rename(env.base / 'original-notices')
    env.notices.mkdir()
    click(view, 'notices')
    assert env.wx.LaunchDefaultApplication.call_count == 1
    view.consent.SetValue(True)
    click(view, 'prepare')
    assert not env.frame.calls and not env.backend.calls
    assert 'notice folder changed' in view.status.GetValue()


def test_resource_settings_open_only_by_explicit_action_and_use_existing_dialog(environment, monkeypatch):
    from carr_library.ui import operations_dialog
    env, view = environment, environment.open()
    opened = Mock()
    monkeypatch.setattr(operations_dialog, 'show_operations', opened)
    assert not env.frame.calls and not env.backend.calls
    click(view, 'resources')
    opened.assert_called_once_with(env.frame)
    assert not env.frame.calls and not env.backend.calls and view.consent.GetValue() is False


@pytest.mark.parametrize('close', [False, True])
def test_stop_and_close_keep_entered_worker_owned_until_actual_settlement(environment, close):
    env, view = environment, environment.open()
    entered, release, acknowledged = Event(), Event(), Event()
    def prepare(output, name, cancelled, progress):
        progress(0, 0, 'Checking fixed files')
        entered.set()
        assert release.wait(5), 'The finite fixture worker was not released.'
        assert cancelled()
        acknowledged.set()
        raise InterruptedError('Hy3 preparation stopped.')
    env.backend.behavior = prepare
    view.consent.SetValue(True)
    click(view, 'prepare')
    worker = Thread(target=env.frame.finish)
    worker.start()
    try:
        assert entered.wait(5), 'The finite fixture worker did not start.'
        env.pump()
        assert view.status.GetValue() == 'Checking fixed files'
        if close:
            event = N(CanVeto=lambda: True, Veto=Mock())
            view.close(event)
            event.Veto.assert_called_once()
        else:
            click(view, 'stop')
        assert view.session.busy and not view.session.closed and not view.dialog.ended
        assert worker.is_alive() and not acknowledged.is_set()
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive() and acknowledged.is_set()
    env.pump()
    assert not view.session.busy
    assert view.session.closed is close and view.dialog.ended is close
    assert not (env.parent / 'hymt3').exists()


def test_close_before_worker_entry_and_late_callbacks_never_prepare_or_report_success(environment):
    env, view = environment, environment.open()
    view.consent.SetValue(True)
    click(view, 'prepare')
    _, done, failed = env.frame.pending
    view.close()
    assert not view.session.closed
    env.finish()
    assert view.session.closed and view.dialog.ended and not env.backend.calls
    previous = view.status.GetValue()
    done({'quality': 'MACHINE_DRAFT_REQUIRES_REVIEW'})
    failed(RuntimeError('Late completion'))
    env.pump()
    assert view.status.GetValue() == previous


def test_library_object_change_before_worker_entry_closes_after_positive_settlement(environment):
    env, view = environment, environment.open()
    view.consent.SetValue(True)
    click(view, 'prepare')
    env.frame.library = N(root=env.root)
    env.frame.finish(deliver=False)
    assert not view.session.closed and not env.backend.calls
    env.pump()
    assert view.session.closed and not view.session.busy and view.dialog.ended


@pytest.mark.parametrize('changed', ['library', 'parent'])
def test_live_directory_replacement_is_detected_by_the_actual_cancellation_callback(environment, changed):
    env, view = environment, environment.open()
    observed = []
    def prepare(output, name, cancelled, progress):
        assert not cancelled()
        directory = env.root if changed == 'library' else env.parent
        directory.rename(env.base / ('original-' + changed))
        directory.mkdir()
        with pytest.raises(InterruptedError):
            cancelled()
        observed.append(True)
        raise InterruptedError('Changed owned directory.')
    env.backend.behavior = prepare
    view.consent.SetValue(True)
    click(view, 'prepare')
    env.finish()
    assert observed == [True] and len(env.backend.calls) == 1
    assert 'Registered' not in view.status.GetValue()
    assert not (env.parent / 'hymt3').exists()


def test_library_replacement_after_worker_return_refuses_success_callback(environment):
    env, view = environment, environment.open()
    view.consent.SetValue(True)
    click(view, 'prepare')
    operation, done, _ = env.frame.pending
    result = operation()
    env.frame.working = False
    env.root.rename(env.base / 'original-library')
    env.root.mkdir()
    done(result)
    env.pump()
    assert not view.session.busy and len(env.backend.calls) == 1
    assert 'Registered' not in view.status.GetValue()
    # The completed source fixture is retained, not removed to conceal failure.
    assert Path(result['manifest_path']).is_file()


@pytest.mark.parametrize('field,value', [
    ('provider_profile_id', 'c' * 32),
    ('manifest_sha256', 'G' * 64),
    ('name', 'Other profile'),
    ('quality', 'TRANSLATION_QUALITY_APPROVED'),
    ('manifest_path', 'relative-manifest.json'),
])
def test_mismatched_preparation_result_does_not_claim_registration(environment, field, value):
    env, view = environment, environment.open()
    env.backend.result_edit = lambda result, output: result.__setitem__(field, value)
    view.consent.SetValue(True)
    click(view, 'prepare')
    env.finish()
    assert len(env.backend.calls) == 1
    assert 'Registered' not in view.status.GetValue()
    assert 'does not match' in view.status.GetValue()
    assert (env.parent / 'hymt3' / 'hymt3-manifest.json').is_file()


def test_manifest_outside_captured_output_is_not_accepted(environment):
    env, view = environment, environment.open()
    env.backend.result_edit = lambda result, output: result.__setitem__(
        'manifest_path', str(env.notices / 'LICENSE.txt'))
    view.consent.SetValue(True)
    click(view, 'prepare')
    env.finish()
    assert 'Registered' not in view.status.GetValue()
    assert 'does not match' in view.status.GetValue()


@pytest.mark.parametrize('key,value', [
    ('min_memory_bytes', 9 * 1024**3 - 1),
    ('cpu_slots', 1),
    ('download_bytes', True),
    ('default_output', 'relative/output'),
])
def test_invalid_fixed_plan_is_refused_before_native_dialog_or_preparation(environment, key, value):
    env = environment
    env.backend.values[key] = value
    with pytest.raises(ValueError, match='setup plan is invalid'):
        env.open()
    assert not env.widgets and not env.frame.calls and not env.backend.calls


def test_invalid_progress_is_a_refused_operation_and_late_progress_is_ignored(environment):
    env, view = environment, environment.open()
    def prepare(output, name, cancelled, progress):
        progress(True, 10, 'Malformed count')
        raise AssertionError('Invalid progress must not be accepted.')
    env.backend.behavior = prepare
    view.consent.SetValue(True)
    click(view, 'prepare')
    env.finish()
    assert 'progress is invalid' in view.status.GetValue()
    assert not view.session.busy and not (env.parent / 'hymt3').exists()
    previous = view.status.GetValue()
    view._display_progress(view.session.generation - 1, 1, 1, 'Stale progress')
    assert view.status.GetValue() == previous



# Explicit prepared-folder recovery is an additional action; all original
# construction/Stop/closed/root/manifest admission contracts above are retained.
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_prepared_recovery_button_is_explicit_localized_and_never_downloads(environment, monkeypatch, language):
    env, view = environment, environment.open(language)
    selected = env.frame.selected_translation
    target = env.parent / 'already-downloaded'
    target.mkdir()
    manifest = target / 'runtime.json'
    manifest.write_bytes(b'{"inert_prepared_fixture":true}\n')
    calls = []
    def recover(output, *, library_root, name, accept_licenses, cancelled, progress):
        assert not cancelled() and accept_licenses is True
        calls.append((output, library_root, name))
        progress(0, 0, 'Checking prepared Hy3 files and registration')
        return dict(runtime_profile_id='d' * 32, provider_profile_id='d' * 32,
            manifest_path=str(manifest), manifest_sha256='e' * 64,
            name=name, quality='MACHINE_DRAFT_REQUIRES_REVIEW')
    monkeypatch.setattr(env.backend, 'register_prepared', recover, raising=False)
    assert ('Зареєструвати підготовлену' if language == 'uk'
            else 'Register &prepared') in view.buttons['recover'].label
    assert ('без повторного' if language == 'uk'
            else 'without another download') in view.details.GetValue()
    assert view.buttons['recover'].enabled and not calls
    view.consent.SetValue(True)
    view.name.SetValue('  Saved drafts  ')
    env.wx.picker_result, env.wx.picker_path = env.wx.ID_OK, str(target)
    click(view, 'recover')
    assert not calls and not env.backend.calls
    assert view.session.busy and not view.buttons['recover'].enabled
    view.name.SetValue('Different later widget value')
    env.finish()
    assert calls == [(target, env.root, 'Saved drafts')]
    assert not env.backend.calls and env.frame.selected_translation is selected
    assert ('Зареєстровано Saved drafts.' if language == 'uk'
            else 'Registered Saved drafts.') in view.status.GetValue()
    assert str(target) in view.status.GetValue() and manifest.is_file()
    assert all(widget.destroyed for widget in env.widgets if isinstance(widget, env.wx.DirDialog))


def test_prepared_recovery_requires_consent_and_cancel_keeps_existing_files(environment, monkeypatch):
    env, view = environment, environment.open()
    recover = Mock()
    monkeypatch.setattr(env.backend, 'register_prepared', recover, raising=False)
    target = env.parent / 'kept'
    target.mkdir()
    original = target / 'keep.txt'
    original.write_bytes(b'Existing prepared or incomplete content.')
    env.wx.picker_path = str(target)
    click(view, 'recover')
    assert not env.frame.calls
    recover.assert_not_called()
    assert 'Read and accept' in view.status.GetValue()
    view.consent.SetValue(True)
    env.wx.picker_result = env.wx.ID_CANCEL
    click(view, 'recover')
    assert not env.frame.calls and not env.backend.calls
    recover.assert_not_called()
    assert original.read_bytes() == b'Existing prepared or incomplete content.'


def test_prepared_recovery_selection_cannot_cross_library_or_changed_modal_root(environment, monkeypatch):
    env, view = environment, environment.open()
    recover = Mock()
    monkeypatch.setattr(env.backend, 'register_prepared', recover, raising=False)
    view.consent.SetValue(True)
    env.wx.picker_result, env.wx.picker_path = env.wx.ID_OK, str(env.root)
    click(view, 'recover')
    assert 'separate from the library' in view.status.GetValue()
    assert not env.frame.calls
    target = env.parent / 'prepared'
    target.mkdir()
    env.wx.picker_path = str(target)
    env.wx.picker_hook = lambda: setattr(env.frame, 'library', N(root=env.root))
    click(view, 'recover')
    recover.assert_not_called()
    assert not env.frame.calls and target.is_dir()


def test_prepared_target_identity_is_rechecked_before_worker_entry(environment, monkeypatch):
    env, view = environment, environment.open()
    target = env.parent / 'prepared'
    target.mkdir()
    (target / 'runtime.json').write_bytes(b'original')
    recover = Mock()
    monkeypatch.setattr(env.backend, 'register_prepared', recover, raising=False)
    view.consent.SetValue(True)
    env.wx.picker_result, env.wx.picker_path = env.wx.ID_OK, str(target)
    click(view, 'recover')
    target.rename(env.parent / 'owned-before-change')
    target.mkdir()
    (target / 'foreign.txt').write_bytes(b'do not replace')
    env.finish()
    recover.assert_not_called()
    assert 'Registered' not in view.status.GetValue()
    assert (target / 'foreign.txt').read_bytes() == b'do not replace'
    assert (env.parent / 'owned-before-change/runtime.json').read_bytes() == b'original'


def test_live_prepared_target_change_is_seen_by_actual_recovery_cancel_callback(environment, monkeypatch):
    env, view = environment, environment.open()
    target = env.parent / 'prepared'
    target.mkdir()
    reached = []
    def recover(output, *, cancelled, **kwargs):
        assert not cancelled()
        output.rename(env.parent / 'owned-original')
        output.mkdir()
        with pytest.raises(InterruptedError, match='prepared folder changed'):
            cancelled()
        reached.append(True)
        raise InterruptedError('Changed prepared directory.')
    monkeypatch.setattr(env.backend, 'register_prepared', recover, raising=False)
    view.consent.SetValue(True)
    env.wx.picker_result, env.wx.picker_path = env.wx.ID_OK, str(target)
    click(view, 'recover')
    env.finish()
    assert reached == [True] and not env.backend.calls
    assert 'Registered' not in view.status.GetValue()
    assert (env.parent / 'owned-original').is_dir() and target.is_dir()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_actual_helper_second_store_failure_then_explicit_ui_recovery_without_download(
        environment, monkeypatch, language):
    from tests.assistant.test_translation_hymt3_setup import Fixture
    from carr_library.assistant import translation_hymt3_setup as service
    from carr_library.providers import ProfileStore
    from carr_library.runtime_settings import EngineProfileStore
    env = environment
    base = env.base / 'actual-setup'
    base.mkdir()
    actual = Fixture(base, monkeypatch)
    env.frame.library = N(root=actual.library)
    env.frame.ui_language = language
    view = ui.HyMT3SetupDialog(env.frame, service=service)
    selected = env.frame.selected_translation
    view.parent.SetValue(str(actual.parent))
    view.folder.SetValue(actual.target.name)
    view.name.SetValue('Actual saved Hy3')
    view.consent.SetValue(True)
    primary = OSError('actual provider-store failure')
    original = ProfileStore._save_locked
    def fail(self, profile, **kwargs):
        if profile.provider == 'hymt3-local-draft':
            raise primary
        return original(self, profile, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(ProfileStore, '_save_locked', fail)
        click(view, 'prepare')
        env.finish()
    engine, = EngineProfileStore(actual.library).snapshot().profiles
    assert ProfileStore(actual.library / 'api-connections.json').profiles() == ()
    assert primary.hymt3_runtime_profile_id == engine.id
    assert str(actual.target) in view.status.GetValue()
    assert ('профіль рушія збережено' if language == 'uk'
            else 'runtime profile was saved') in view.status.GetValue()
    assert ('без повторного' if language == 'uk'
            else 'without another download') in view.status.GetValue()
    assert ('Зареєстровано Actual' if language == 'uk'
            else 'Registered Actual') not in view.status.GetValue()
    actual.assert_closed()
    actual.no_download()
    env.wx.picker_result, env.wx.picker_path = env.wx.ID_OK, str(actual.target)
    click(view, 'recover')
    assert view.session.busy and not view.buttons['prepare'].enabled
    env.finish()
    saved, = ProfileStore(actual.library / 'api-connections.json').profiles()
    assert saved.id == engine.id and saved.provider == 'hymt3-local-draft'
    assert len(EngineProfileStore(actual.library).snapshot().profiles) == 1
    assert env.frame.selected_translation is selected
    assert ('Зареєстровано Actual saved Hy3.' if language == 'uk'
            else 'Registered Actual saved Hy3.') in view.status.GetValue()
    assert ('потребує перевірки' if language == 'uk'
            else 'still needs verification') not in view.status.GetValue()
    assert len(actual.requests) == 2
    actual.assert_closed()


@pytest.mark.parametrize('close', [False, True])
def test_partial_staging_location_is_reported_only_after_worker_settlement(environment, close):
    env, view = environment, environment.open('uk')
    entered, release = Event(), Event()
    stage = env.parent / '.hymt3-prepare-finite'
    def prepare(output, name, cancelled, progress):
        stage.mkdir()
        (stage / 'runtime-download.zip').write_bytes(b'actual retained partial fixture')
        entered.set()
        assert release.wait(5)
        assert cancelled()
        error = InterruptedError('Actual controlled setup cancellation.')
        error.hymt3_retained_stage = str(stage)
        raise error
    env.backend.behavior = prepare
    view.consent.SetValue(True)
    click(view, 'prepare')
    worker = Thread(target=env.frame.finish)
    worker.start()
    try:
        assert entered.wait(5)
        if close:
            view.close()
        else:
            click(view, 'stop')
        assert worker.is_alive() and view.session.busy
        assert str(stage) not in view.status.GetValue()
        env.frame.report.assert_not_called()
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    env.pump()
    if close:
        assert view.session.closed and view.dialog.ended
        env.frame.report.assert_called_once()
        displayed = env.frame.report.call_args.args[0]
    else:
        assert not view.session.closed and not view.session.busy
        env.frame.report.assert_not_called()
        displayed = view.status.GetValue()
    assert str(stage) in displayed and 'Часткові файли' in displayed
    assert 'не є зареєстрованим' in displayed
    assert (stage / 'runtime-download.zip').read_bytes() == b'actual retained partial fixture'


@pytest.mark.parametrize('kind', ['foreign-complete', 'foreign-partial', 'relative-partial'])
def test_unbound_error_path_attributes_never_become_owned_recovery_guidance(environment, kind):
    env, view = environment, environment.open()
    foreign = env.base / 'foreign'
    foreign.mkdir()
    def prepare(output, name, cancelled, progress):
        error = RuntimeError('Actual setup failure.')
        if kind == 'foreign-complete':
            error.hymt3_prepared_output = str(foreign)
        elif kind == 'foreign-partial':
            error.hymt3_retained_stage = str(foreign / '.hymt3-prepare-x')
        else:
            error.hymt3_retained_stage = 'relative/.hymt3-prepare-x'
        raise error
    env.backend.behavior = prepare
    view.consent.SetValue(True)
    click(view, 'prepare')
    env.finish()
    assert view._retained_error is None
    assert 'Actual setup failure.' in view.status.GetValue()
    assert str(foreign) not in view.status.GetValue()
    assert 'Files remain in' not in view.status.GetValue()
    assert not env.wx.LaunchDefaultApplication.called
