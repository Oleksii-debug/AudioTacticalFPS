"""Pure/native-controller boundary; no wx, voice engine or model is needed."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio.models import Effect, effect_controls
from carr_library.ui import audio_effects
from carr_library.ui.audio_studio import AudioStudioDialog, StudioController


def fields(kind, **changes):
    values = {name: str(spec['default']) for name, spec in effect_controls()[kind].items()}
    values.update(changes)
    return values


def test_editing_without_changes_keeps_omitted_legacy_controls_and_bypass():
    previous = Effect('compressor', (('ratio', 2.5),), enabled=False)
    result = audio_effects.effect_fields('compressor', fields('compressor', ratio='2.5'), existing=previous)
    assert result == previous
    changed = audio_effects.effect_fields('compressor', fields('compressor', ratio='2.5', mix='.5'),
                                         existing=previous)
    assert changed == Effect('compressor', (('ratio', 2.5), ('mix', .5)), enabled=False)


@pytest.mark.parametrize('changes', [{'ratio': 'nan'}, {'ratio': 'true'}, {'ratio': '1000'},
                                    {'mix': '-.1'}, {'ratio': 2}])
def test_native_fields_reject_untyped_and_out_of_range_parameters(changes):
    with pytest.raises(ValueError):
        audio_effects.effect_fields('compressor', fields('compressor', **changes))


def test_new_effect_fields_keep_displayed_defaults_explicit():
    effect = audio_effects.effect_fields('delay', fields('delay'))
    assert dict(effect.parameters) == {'delay_ms': 250, 'decay': .25, 'mix': .25}


@pytest.fixture
def dialog(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    controller = StudioController(private_root=root)
    controller.new('[effect Narrator gain gain_db=-3]\nExact source.', input_kind='script')
    errors, messages, refreshed = [], [], []
    value = SimpleNamespace(controller=controller, closed=False, dialog=object(),
                            _capture=lambda: None, _error=errors.append,
                            _refresh_text=lambda: refreshed.append(True),
                            _message=lambda message, **kwargs: messages.append(message),
                            script=SimpleNamespace(SetFocus=lambda: None))
    return value, errors, messages, refreshed


def test_native_accept_commits_once_and_cancel_keeps_original_draft(dialog, monkeypatch):
    window, errors, messages, refreshed = dialog
    original = window.controller.script

    def cancel(parent, editor, **kwargs):
        editor.bypass('Narrator', 0)
        return None

    monkeypatch.setattr(audio_effects, 'show_effect_editor', cancel)
    AudioStudioDialog.add_effect(window)
    assert not errors and not refreshed
    assert window.controller.script == original and not window.controller.draft.edits

    def accept(parent, editor, **kwargs):
        editor.bypass('Narrator', 0)
        return editor.script()

    monkeypatch.setattr(audio_effects, 'show_effect_editor', accept)
    AudioStudioDialog.add_effect(window)
    assert not errors and refreshed and messages
    assert window.controller.draft.source_text == original
    assert len(window.controller.draft.edits) == 1
    assert 'enabled=false' in window.controller.script
    assert window.controller.draft.undo() and window.controller.script == original


@pytest.mark.parametrize('change', ['script', 'voice', 'language', 'project', 'draft', 'mode', 'close'])
def test_native_accept_refuses_a_stale_project_or_runtime_selection(dialog, monkeypatch, change):
    window, errors, messages, refreshed = dialog
    controller = window.controller

    def stale(parent, editor, **kwargs):
        editor.bypass('Narrator', 0)
        if change == 'script':
            controller.edit_script(controller.script + '\nNew words.')
        elif change == 'voice':
            controller.configure(voice='another:voice')
        elif change == 'language':
            controller.configure(language='uk')
        elif change == 'project':
            controller.project_id = '1' * 32
        elif change == 'draft':
            from carr_library.reader.narration_text import NarrationDraft
            controller.draft = NarrationDraft(controller.script, source_id='another-source')
        elif change == 'mode':
            controller.input_kind = 'narration'
        else:
            window.closed = True
        return editor.script()

    monkeypatch.setattr(audio_effects, 'show_effect_editor', stale)
    AudioStudioDialog.add_effect(window)
    assert len(errors) == 1 and 'changed' in str(errors[0])
    assert 'enabled=false' not in controller.script
    assert not refreshed and not messages


def test_literal_narration_is_never_interpreted_as_effect_instructions(dialog, monkeypatch):
    window, errors, _, _ = dialog
    window.controller.input_kind = 'narration'
    monkeypatch.setattr(audio_effects, 'show_effect_editor',
                        lambda *args, **kwargs: pytest.fail('Literal text opened the script editor.'))
    AudioStudioDialog.add_effect(window)
    assert len(errors) == 1 and 'Structured' in str(errors[0])
    assert not window.controller.draft.edits


def test_preset_destination_guards_current_project_recovery_and_original(dialog, monkeypatch, tmp_path):
    window, errors, _, _ = dialog
    project = tmp_path / 'project.json'
    source = tmp_path / 'source.txt'
    source.write_bytes(b'Original source')
    window.controller.project_path = project
    window.controller.source_reference = {'kind': 'local-text', 'original_path': str(source)}

    def examine(parent, editor, *, protect_destination, **kwargs):
        for target in (source, project, project.with_name(project.name + '.recovery.json')):
            with pytest.raises(ValueError, match='original source'):
                protect_destination(target)
        protect_destination(tmp_path / 'separate-preset.json')
        return None

    monkeypatch.setattr(audio_effects, 'show_effect_editor', examine)
    AudioStudioDialog.add_effect(window)
    assert not errors and source.read_bytes() == b'Original source'


def test_managed_save_open_and_complete_backup_keep_chain_and_source(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.audio.effect_editing import RoleEffectEditor
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    from carr_library.audio.production import parse_script

    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Effects')
    controller = StudioController(private_root=app.root)
    source = '[effect Narrator gain gain_db=-6]\nТочні слова.'
    controller.new(source, input_kind='script')
    editor = RoleEffectEditor(source)
    editor.bypass('Narrator', 0)
    editor.add('Narrator', Effect('limiter', (('ceiling_db', -3),)))
    controller.edit_script(editor.script())
    controller.save_in_library()
    relative = controller.project_path.relative_to(app.root)
    digest = create_backup(app, tmp_path / 'backup')
    verify_backup(tmp_path / 'backup', digest)
    restore_backup(tmp_path / 'backup', tmp_path / 'restored', digest)
    reopened = StudioController(private_root=tmp_path / 'restored').open(tmp_path / 'restored' / relative)
    assert reopened.draft.source_text == source
    assert reopened.script == controller.script
    assert parse_script(reopened.script).roles[0].effects == (
        Effect('gain', (('gain_db', -6.0),), enabled=False),
        Effect('limiter', (('ceiling_db', -3.0),)))


def test_master_apply_uses_the_same_single_undoable_native_draft_edit(dialog, monkeypatch):
    from carr_library.audio.production import parse_script

    window, errors, _, refreshed = dialog
    original = window.controller.script
    def accept(parent, editor, **kwargs):
        editor.add(None, Effect('gain', (('gain_db', -6),)))
        editor.set_master_mix(.5)
        return editor.script()
    monkeypatch.setattr(audio_effects, 'show_effect_editor', accept)
    AudioStudioDialog.add_effect(window)
    assert not errors and refreshed and len(window.controller.draft.edits) == 1
    plan = parse_script(window.controller.script)
    assert plan.schema_version == 3 and plan.master_mix == .5
    assert plan.master_effects == (Effect('gain', (('gain_db', -6.0),)),)
    assert plan.roles == parse_script(original).roles
    assert window.controller.draft.source_text == original
    assert window.controller.draft.undo() and window.controller.script == original



def test_graphic_equalizer_numeric_fields_preserve_omitted_zero_settings_and_bypass():
    from carr_library.audio.models import Effect, effect_controls
    from carr_library.ui.audio_effects import effect_fields
    definitions = effect_controls()['graphic_equalizer']
    fields = {name: str(spec['default']) for name, spec in definitions.items()}
    original = Effect('graphic_equalizer', (('band_1000_db', -3),), enabled=False)
    fields['band_1000_db'] = '-3'
    assert effect_fields('graphic_equalizer', fields, existing=original) == original
    fields['band_250_db'] = '2.5'
    changed = effect_fields('graphic_equalizer', fields, existing=original)
    assert changed == Effect('graphic_equalizer', (('band_1000_db', -3.0), ('band_250_db', 2.5)),
                             enabled=False)
    assert len(effect_fields('graphic_equalizer', fields).parameters) == 10
    assert all(spec['label'].endswith('Hz band gain') for spec in definitions.values())


def test_music_native_fields_use_the_single_typed_direction_policy():
    from dataclasses import asdict
    from carr_library.audio.models import MusicDirection
    values = {name: str(value) for name, value in asdict(MusicDirection()).items()}
    assert audio_effects.music_direction_fields(values) == MusicDirection()
    changed = {**values, 'genre': 'classical', 'instrumentation': 'strings',
               'key': 'D', 'mode': 'minor', 'meter': '3/4', 'intensity': '.4'}
    assert audio_effects.music_direction_fields(changed) == MusicDirection(
        'classical', 'strings', 'D', 'minor', '3/4', .4)


@pytest.mark.parametrize('name,value', [('intensity', 'nan'), ('fade_in', '-1'), ('fade_out', '61'),
                                      ('meter', '7/8'), ('key', 'H'), ('genre', 'command'),
                                      ('instrumentation', '../model'), ('intensity', 1)])
def test_native_direction_fields_refuse_untyped_or_unbounded_choices(name, value):
    from dataclasses import asdict
    from carr_library.audio.models import MusicDirection
    values = {field: str(current) for field, current in asdict(MusicDirection()).items()}
    values[name] = value
    with pytest.raises(ValueError):
        audio_effects.music_direction_fields(values)


def test_native_routing_requires_explicit_centered_pan_and_typed_mono_choice():
    from carr_library.audio.models import Role
    original = Role('Alice', pan=.25)
    with pytest.raises(ValueError, match='centered'):
        audio_effects.route_fields(original, 'left', '1', '.25')
    selected = audio_effects.route_fields(original, 'left', '1', '0')
    assert selected.route == 'left' and selected.stem_channels == 1 and selected.pan == 0
    assert original.pan == .25 and original.route == 'stereo'


@pytest.mark.parametrize('scope', ['scene', 'music', 'routing'])
def test_existing_studio_accepts_one_explicit_extension_as_one_undoable_draft_edit(dialog, monkeypatch, scope):
    from carr_library.audio.models import MusicCue, MusicDirection
    window, errors, messages, refreshed = dialog
    original = window.controller.script
    def accept(parent, editor, **options):
        if scope == 'scene':
            editor.add(('scene', editor.plan.scenes[0].id), Effect('gain', (('gain_db', -2),)))
            editor.set_scene_mix(editor.plan.scenes[0].id, .5)
        elif scope == 'music':
            editor.set_music(editor.plan.scenes[0].id, MusicCue(direction=MusicDirection(key='D')))
        else:
            editor.set_route('Narrator', 'left', 1)
        return editor.script()
    monkeypatch.setattr(audio_effects, 'show_effect_editor', accept)
    AudioStudioDialog.add_effect(window)
    assert errors == [] and len(refreshed) == 1 and messages
    assert window.controller.draft.source_text == original
    assert len(window.controller.draft.edits) == 1
    assert window.controller.draft.undo() and window.controller.script == original

@pytest.mark.parametrize('kind', ['routing', 'music'])
@pytest.mark.parametrize('outcome', ['accept', 'child-destroy', 'parent-destroy',
                                     'deleted-peer-error', 'live-error'])
def test_new_native_modal_uses_only_live_captured_owner_and_preserves_unrelated_errors(
        monkeypatch, kind, outcome):
    """Deleted-peer model; the Windows probe separately performs actual Destroy."""
    import sys
    from carr_library.audio.models import Role, Scene, Pause

    windows, invalid_reads = [], []
    failure = RuntimeError('specific native modal failure')

    class Window:
        serial = 0
        def __init__(self, parent=None, *, value='', choices=(), **options):
            Window.serial += 1
            self.identity, self.parent = Window.serial, parent
            self.children, self.deleted, self.destroy_calls = [], False, 0
            self.value, self.choices, self.selection = value, list(choices), 0
            if parent is not None:
                parent.children.append(self)
        def GetId(self):
            if self.deleted:
                raise RuntimeError('wrapped native peer has been deleted')
            return self.identity
        def IsBeingDeleted(self):
            return self.deleted
        def _close(self):
            self.deleted = True
            for child in self.children:
                child._close()
        def Destroy(self):
            if self.deleted:
                raise AssertionError('Destroyed native peer was destroyed a second time')
            self.destroy_calls += 1
            self._close()
        def _read(self):
            if self.deleted:
                invalid_reads.append(self.identity)
                raise AssertionError('Deleted native control was read')
        def SetName(self, value):
            self.name = value
        def SetSelection(self, value):
            self.selection = value
        def GetSelection(self):
            self._read()
            return self.selection
        def GetStringSelection(self):
            self._read()
            return self.choices[self.selection]
        def GetValue(self):
            self._read()
            return self.value
        def Enable(self, value):
            self.enabled = value
        def Bind(self, *args):
            pass
        def SetSizerAndFit(self, layout):
            pass
        def CreateSeparatedButtonSizer(self, flags):
            return object()

    class Dialog(Window):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            windows.append(self)
        def ShowModal(self):
            if outcome == 'parent-destroy':
                self.parent.Destroy()
            elif outcome in ('child-destroy', 'deleted-peer-error'):
                self.Destroy()
            if outcome in ('deleted-peer-error', 'live-error'):
                raise failure
            return 1

    class Choice(Window):
        pass

    class Sizer:
        def __init__(self, *args, **kwargs):
            pass
        def Add(self, *args, **kwargs):
            pass
        def AddGrowableCol(self, *args):
            pass

    fake = SimpleNamespace(Dialog=Dialog, Choice=Choice, TextCtrl=Window, StaticText=Window,
        BoxSizer=Sizer, FlexGridSizer=Sizer, DEFAULT_DIALOG_STYLE=1, RESIZE_BORDER=2,
        VERTICAL=1, EXPAND=2, ALL=4, ALIGN_CENTER_VERTICAL=8, OK=16, CANCEL=32,
        ID_OK=1, EVT_CHOICE=object())
    monkeypatch.setitem(sys.modules, 'wx', fake)
    parent = Window()
    def invoke():
        if kind == 'routing':
            return audio_effects.edit_role_routing(parent, Role('Narrator'), ('stereo', 2, 0))
        return audio_effects.edit_scene_music(parent, Scene('scene-1', 'Exact scene', (Pause('pause-1', .1),)), 1, None)
    if outcome == 'live-error':
        with pytest.raises(RuntimeError) as raised:
            invoke()
        assert raised.value is failure
    else:
        result = invoke()
        if outcome == 'accept':
            if kind == 'routing':
                assert result == Role('Narrator')
            else:
                assert result == (1, None)
        else:
            assert result is None
    assert invalid_reads == []
    assert len(windows) == 1 and windows[0].deleted
    assert windows[0].destroy_calls == (0 if outcome == 'parent-destroy' else 1)
    assert parent.deleted == (outcome == 'parent-destroy')



@pytest.fixture
def modal_loop_contract():
    """Model wx's active-modal-loop rule; native visits remain separate gates."""
    events, active = [], []

    class Dialog:
        serial = 1000

        def __init__(self, parent=None, **options):
            Dialog.serial += 1
            self.identity = Dialog.serial
            self.parent = parent
            self.deleted = False
            self.modal = False
            self.callback = lambda: None
            self.result = 1
            self.native_results = []
            self.native_calls = 0
            self.ends = []
            self.shown = 0

        def GetId(self):
            if self.deleted:
                raise RuntimeError('The exact native dialog has been deleted.')
            return self.identity

        def IsBeingDeleted(self):
            return self.deleted

        def IsModal(self):
            return self.modal

        def EndModal(self, code):
            assert active and active[-1] is self, 'Only the active modal loop may exit.'
            self.ends.append(code)
            events.append(('end-child', self))

        def ShowModal(self):
            self.shown += 1
            self.modal = True
            active.append(self)
            try:
                self.callback()
                return self.result
            finally:
                assert active[-1] is self
                active.pop()
                self.modal = False
                events.append(('modal-returned', self))

        def Destroy(self):
            assert not active or active[-1] is self, 'Native owner Destroy cannot exit an inactive loop.'
            self.native_calls += 1
            events.append(('native-destroy', self))
            result = self.native_results.pop(0) if self.native_results else True
            if result:
                self.deleted = True
            return result

    wx = SimpleNamespace(Dialog=Dialog, ID_OK=1, ID_CANCEL=0)
    owner = audio_effects._effect_editor_dialog(wx, None, title='Exact effect owner')
    owner.modal = True
    active.append(owner)
    return SimpleNamespace(wx=wx, owner=owner, events=events, active=active)


@pytest.mark.parametrize('outcome', ['accepted', 'cancelled', 'raised'])
def test_nested_owner_destroy_waits_for_exact_child_return_and_revokes_values(modal_loop_contract, outcome):
    model = modal_loop_contract
    owner = model.owner
    child = model.wx.Dialog(owner)
    identity = owner.GetId()
    original_failure = RuntimeError('The child operation failed.')
    if outcome == 'cancelled':
        child.result = model.wx.ID_CANCEL

    def destroy_owner():
        assert owner.Destroy() is True
        assert owner.Destroy() is True
        assert owner.native_calls == 0
        assert child.ends == [model.wx.ID_CANCEL]
        assert not audio_effects._native_window_current(owner, identity)
        if outcome == 'raised':
            raise original_failure

    child.callback = destroy_owner
    if outcome == 'raised':
        with pytest.raises(RuntimeError) as raised:
            audio_effects._show_effect_child(owner, child)
        assert raised.value is original_failure
    else:
        returned = audio_effects._show_effect_child(owner, child)
        assert returned == child.result
        assert not audio_effects._native_window_current(owner, identity)
    assert model.events == [('end-child', child), ('modal-returned', child), ('native-destroy', owner)]
    assert owner.native_calls == 1 and owner.deleted
    assert child.ends == [model.wx.ID_CANCEL]
    assert owner.Destroy() is True and owner.native_calls == 1
    later = model.wx.Dialog(owner)
    assert audio_effects._show_effect_child(owner, later) == model.wx.ID_CANCEL
    assert later.shown == 0


def test_owner_without_active_child_preserves_native_destroy_result_and_retry(modal_loop_contract):
    owner = modal_loop_contract.owner
    owner.native_results = [False, True]
    assert owner.Destroy() is False
    assert owner.native_calls == 1 and not owner.deleted
    assert owner.Destroy() is True
    assert owner.native_calls == 2 and owner.deleted
    assert owner.Destroy() is True and owner.native_calls == 2


@pytest.mark.parametrize('change', ['identity', 'deleted'])
def test_owner_destroy_does_not_end_replaced_or_deleted_child_modal(modal_loop_contract, change):
    model = modal_loop_contract
    owner, child = model.owner, model.wx.Dialog(model.owner)

    def revoke_child():
        if change == 'identity':
            child.identity += 1
        else:
            child.deleted = True
        assert owner.Destroy() is True
        assert owner.native_calls == 0 and child.ends == []

    child.callback = revoke_child
    audio_effects._show_effect_child(owner, child)
    assert child.ends == []
    assert model.events == [('modal-returned', child), ('native-destroy', owner)]
    assert owner.native_calls == 1


def test_nested_effect_owner_rejects_reentrant_child_before_native_entry(modal_loop_contract):
    model = modal_loop_contract
    owner = model.owner
    child, unexpected = model.wx.Dialog(owner), model.wx.Dialog(owner)

    def reenter():
        with pytest.raises(RuntimeError, match='already active'):
            audio_effects._show_effect_child(owner, unexpected)
        assert unexpected.shown == 0
        assert owner.native_calls == 0

    child.callback = reenter
    assert audio_effects._show_effect_child(owner, child) == model.wx.ID_OK
    assert owner.native_calls == 0 and child.ends == []
    assert owner.Destroy() is True and owner.native_calls == 1


def test_effect_child_on_ordinary_parent_keeps_original_showmodal_contract(modal_loop_contract):
    model = modal_loop_contract
    parent = SimpleNamespace()
    child = model.wx.Dialog(parent)
    child.result = 17
    assert audio_effects._show_effect_child(parent, child) == 17
    assert child.shown == 1 and child.ends == []



def test_child_endmodal_failure_keeps_revoked_owner_retryable_until_return(modal_loop_contract):
    model = modal_loop_contract
    owner, child = model.owner, model.wx.Dialog(model.owner)
    original = child.EndModal
    original_failure = RuntimeError('Native EndModal has not completed.')
    attempts = []

    def fail_once(code):
        attempts.append(code)
        if len(attempts) == 1:
            raise original_failure
        return original(code)

    child.EndModal = fail_once

    def request_and_retry():
        with pytest.raises(RuntimeError) as raised:
            owner.Destroy()
        assert raised.value is original_failure
        assert owner.native_calls == 0 and not owner.deleted
        assert not audio_effects._native_window_current(owner, owner.GetId())
        assert child.ends == []
        assert owner.Destroy() is True
        assert owner.Destroy() is True
        assert attempts == [model.wx.ID_CANCEL, model.wx.ID_CANCEL]
        assert child.ends == [model.wx.ID_CANCEL] and owner.native_calls == 0

    child.callback = request_and_retry
    audio_effects._show_effect_child(owner, child)
    assert model.events == [('end-child', child), ('modal-returned', child), ('native-destroy', owner)]
    assert owner.deleted and owner.native_calls == 1
