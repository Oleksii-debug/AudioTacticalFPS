"""Numeric wx boundary contracts using controlled widgets; no NVDA claim."""
import ast
from dataclasses import replace
import inspect
import sys
from types import SimpleNamespace

import pytest

from carr_library.audio.effect_editing import EffectPreset, RoleEffectEditor
from carr_library.audio.graphic_equalizer import (
    GRAPHIC_EQ_FREQUENCIES, graphic_equalizer_preset, graphic_equalizer_settings,
)
from carr_library.audio.models import Effect
from carr_library.ui import audio_effects
from carr_library.ui.studio_labels import studio_text


class Control:
    def __init__(self, parent=None, *args, value='', label='', **kwargs):
        self.parent, self.value, self.label = parent, value, args[1] if len(args) > 1 else label
        self.name, self.handlers, self.enabled, self.focused = '', {}, True, False

    def SetName(self, value):
        self.name = value

    def GetValue(self):
        return self.value

    def ChangeValue(self, value):
        self.value = value

    SetValue = ChangeValue

    def SetFocus(self):
        self.focused = True

    def Wrap(self, width):
        pass

    def Bind(self, event, handler):
        self.handlers[event] = handler

    def Enable(self, value):
        self.enabled = value


class Sizer:
    def __init__(self, *args, **kwargs):
        pass

    def Add(self, *args, **kwargs):
        pass

    def AddGrowableCol(self, *args):
        pass


@pytest.fixture
def wx_peer(monkeypatch):
    pending, dialogs = [], []

    class Dialog(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.result, self.destroyed, self.modal = None, False, False
            dialogs.append(self)

        def ShowModal(self):
            self.modal = True
            while pending:
                function, args = pending.pop(0)
                function(*args)
            assert self.result is not None, 'The controlled action did not settle the dialog.'
            return self.result

        def EndModal(self, result):
            self.result, self.modal = result, False

        def IsModal(self):
            return self.modal

        def Destroy(self):
            self.destroyed = True

        def SetSizerAndFit(self, layout):
            pass

        def GetSize(self):
            return (800, 700)

        def SetMinSize(self, size):
            pass

        def SetEscapeId(self, identifier):
            self.escape = identifier

    wx = SimpleNamespace(Dialog=Dialog, TextCtrl=Control, StaticText=Control, CheckBox=Control,
                         Button=Control, BoxSizer=Sizer, FlexGridSizer=Sizer,
                         CallAfter=lambda function, *args: pending.append((function, args)),
                         EVT_BUTTON='button', EVT_KEY_DOWN='key', ID_OK=1, ID_CANCEL=2, ID_ANY=3,
                         WXK_UP=315, WXK_DOWN=317)
    for name in ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
                 'ALL', 'EXPAND', 'ALIGN_CENTER_VERTICAL', 'TE_READONLY', 'ALIGN_RIGHT'):
        setattr(wx, name, 0)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx, dialogs


def key(control, wx, code, modifiers=0):
    result = SimpleNamespace(skipped=False)
    event = SimpleNamespace(GetKeyCode=lambda: code, GetModifiers=lambda: modifiers,
                            Skip=lambda: setattr(result, 'skipped', True))
    control.handlers[wx.EVT_KEY_DOWN](event)
    return result


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_named_dialog_opens_custom_chain_neutral_and_cancel_retains_every_record(wx_peer, language):
    wx, dialogs = wx_peer
    custom = EffectPreset('Legacy custom', (Effect('equalizer', (('gain_db', 2),)),))
    original = custom.to_text()

    def ready(dialog, entries, bypass, buttons, status):
        assert len(entries) == 10 and all(entry.GetValue() == '0' for entry in entries)
        assert not bypass.GetValue()
        assert dialog.name == studio_text(language, 'Graphic equalizer preset')
        assert entries[0].focused
        for frequency, entry in zip(GRAPHIC_EQ_FREQUENCIES, entries):
            assert entry.name == studio_text(language,
                '{frequency} Hz gain ({minimum} to {maximum} dB; step {step})',
                frequency=f'{frequency:g}', minimum=-12, maximum=12, step=.5)
        assert all(button.name == button.label for button in buttons.values())
        assert status.name == studio_text(language, 'Graphic equalizer status')
        entries[3].ChangeValue('6')
        dialog.EndModal(wx.ID_CANCEL)

    assert audio_effects.edit_graphic_equalizer(None, existing=custom, language=language,
                                               on_ready=ready) is None
    assert custom.to_text() == original
    assert dialogs[0].destroyed and dialogs[0].escape == wx.ID_CANCEL


def test_native_numeric_callbacks_step_clamp_skip_modified_keys_and_reset(wx_peer):
    wx, _ = wx_peer

    def ready(dialog, entries, bypass, buttons, status):
        first = entries[0]
        key(first, wx, wx.WXK_UP)
        assert first.GetValue() == '0.5' and '0.5 dB' in status.GetValue()
        key(first, wx, wx.WXK_DOWN)
        assert first.GetValue() == '0'
        assert key(first, wx, wx.WXK_UP, modifiers=1).skipped
        assert key(first, wx, ord('A')).skipped
        assert first.GetValue() == '0'
        first.ChangeValue('12')
        key(first, wx, wx.WXK_UP)
        assert first.GetValue() == '12'
        first.ChangeValue('-12')
        key(first, wx, wx.WXK_DOWN)
        assert first.GetValue() == '-12'
        first.ChangeValue('nan')
        key(first, wx, wx.WXK_UP)
        assert first.GetValue() == 'nan' and status.focused and dialog.IsModal()
        bypass.SetValue(True)
        entries[9].ChangeValue('6')
        buttons['reset'].handlers[wx.EVT_BUTTON](None)
        assert all(entry.GetValue() == '0' for entry in entries) and not bypass.GetValue()
        assert 'zero' in status.GetValue() and entries[0].focused
        buttons['preview'].handlers[wx.EVT_BUTTON](None)

    preset = audio_effects.edit_graphic_equalizer(None, on_ready=ready)
    assert preset == graphic_equalizer_preset()
    assert not any(effect.enabled for effect in preset.effects)


@pytest.mark.parametrize('invalid', ['nan', 'inf', 'twelve', '-12.1', '12.1', ''])
def test_invalid_numeric_preview_keeps_dialog_open_until_corrected(wx_peer, invalid):
    wx, dialogs = wx_peer

    def ready(dialog, entries, bypass, buttons, status):
        entries[6].ChangeValue(invalid)
        buttons['preview'].handlers[wx.EVT_BUTTON](None)
        assert dialog.IsModal() and dialog.result is None and status.focused
        assert entries[6].GetValue() == invalid
        entries[6].ChangeValue('3')
        buttons['preview'].handlers[wx.EVT_BUTTON](None)

    preset = audio_effects.edit_graphic_equalizer(None, on_ready=ready)
    assert dict(preset.effects[6].parameters)['gain_db'] == 3
    assert preset.effects[6].enabled and dialogs[0].destroyed


def test_bypass_and_exact_reopen_keep_gains_name_and_legacy_parameter_order(wx_peer):
    wx, _ = wx_peer
    preset = graphic_equalizer_preset((6, -6, 0, 0, 0, 3, 0, 0, 0, 0), name='Мій звук')
    # Existing legal parameter ordering is preserved on an unchanged review.
    preset = replace(preset, effects=tuple(replace(effect, parameters=tuple(reversed(effect.parameters)))
                                           for effect in preset.effects))

    def unchanged(dialog, entries, bypass, buttons, status):
        assert entries[0].GetValue() == '6' and not bypass.GetValue()
        buttons['preview'].handlers[wx.EVT_BUTTON](None)

    assert audio_effects.edit_graphic_equalizer(None, existing=preset, on_ready=unchanged) is preset

    def bypassed(dialog, entries, bypass, buttons, status):
        bypass.SetValue(True)
        buttons['preview'].handlers[wx.EVT_BUTTON](None)

    result = audio_effects.edit_graphic_equalizer(None, existing=preset, on_ready=bypassed)
    assert result.name == preset.name and not any(effect.enabled for effect in result.effects)
    assert graphic_equalizer_settings(result.effects) == ((6, -6, 0, 0, 0, 3, 0, 0, 0, 0), True)
    assert any(effect.enabled for effect in preset.effects)


@pytest.mark.parametrize('fields', [('0',) * 9, ['0'] * 10, (0,) * 10])
def test_native_field_boundary_rejects_missing_or_untyped_values(fields):
    with pytest.raises(ValueError):
        audio_effects.graphic_equalizer_fields(fields)


def outer_harness(candidate, *, loaded=None, source='[effect Narrator gain gain_db=-3]\nExact words.'):
    # Exercise the actual outer callback, with only the modal interaction
    # replaced. Its existing explicit Apply action remains authoritative.
    tree = ast.parse(inspect.getsource(audio_effects.show_effect_editor))
    callbacks = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                 and node.name in ('preview_preset', 'preset_action')}
    factory = ast.parse('def factory(loaded):\n    return preset_action\n')
    factory.body[0].body[:0] = [callbacks['preview_preset'], callbacks['preset_action']]
    ast.fix_missing_locations(factory)
    editor = RoleEffectEditor(source)
    name, preview, button = Control(), Control(), Control()
    button.Enable(False)
    messages, inputs = [], []

    def configure(parent, *, existing, language):
        inputs.append(existing)
        return candidate

    namespace = dict(dialog=SimpleNamespace(IsModal=lambda: True), current_role=lambda: 'Narrator', editor=editor,
        refresh=lambda: None, target_name=str, preset_name=name, preview=preview,
        buttons={'apply_preset': button}, report=messages.append,
        language='en', tr=lambda message, **values: studio_text('en', message, **values),
        effect_summary=audio_effects.effect_summary, graphic_equalizer_settings=graphic_equalizer_settings,
        edit_graphic_equalizer=configure)
    exec(compile(factory, '<actual effect preset callbacks>', 'exec'), namespace)
    return SimpleNamespace(action=namespace['factory'](loaded), editor=editor, name=name,
                           preview=preview, button=button, messages=messages, inputs=inputs)


def test_outer_graphic_preview_is_inert_and_only_explicit_apply_replaces_chain():
    candidate = graphic_equalizer_preset((0, 0, 0, 0, 0, 3, 0, 0, 0, 0))
    harness = outer_harness(candidate)
    original = harness.editor.script()
    harness.action('graphic_preset')
    assert harness.editor.script() == original
    assert harness.button.enabled and candidate.name in harness.preview.GetValue()
    assert harness.inputs[0].effects == harness.editor.effects('Narrator')
    harness.action('apply_preset')
    assert harness.editor.effects('Narrator') == candidate.effects
    assert harness.editor.original_script == original and harness.editor.effects(None) == ()


def test_outer_cancel_preserves_loaded_candidate_and_current_custom_chain():
    previous = graphic_equalizer_preset((0, 0, 0, 0, 0, -3, 0, 0, 0, 0), name='Prior review')
    harness = outer_harness(None, loaded=previous)
    original = harness.editor.script()
    harness.action('graphic_preset')
    assert harness.inputs == [previous] and harness.editor.script() == original
    harness.action('apply_preset')
    assert harness.editor.effects('Narrator') == previous.effects


def test_outer_reopen_reads_selected_chain_after_generic_preset_use():
    selected = graphic_equalizer_preset((0, 0, 0, 0, 0, -3, 0, 0, 0, 0))
    editor = RoleEffectEditor('Exact words.')
    editor.apply_preset('Narrator', selected)
    custom = EffectPreset('Other', (Effect('compressor'),))
    harness = outer_harness(None, loaded=custom, source=editor.script())
    harness.action('graphic_preset')
    assert harness.inputs[0].effects == selected.effects
    assert harness.editor.script() == editor.script()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('bypassed', [False, True])
@pytest.mark.parametrize('adjust', [False, True])
def test_exact_old_preset_reopens_without_unrequested_rounding(
        wx_peer, tmp_path, language, bypassed, adjust):
    from carr_library.audio.effect_editing import load_preset, save_preset
    from carr_library.research.export_file import capture_export_destination

    wx, _ = wx_peer
    gains = (0.123456789012345, -1.23456789012345, 0, 3.141592653589793,
             0, -0.000000123456789012345, 0, 0, 0, 0)
    preset = graphic_equalizer_preset(gains, bypass=bypassed, name='Мій точний еквалайзер')
    # Preserve the historical parameter ordering on an unchanged review.
    preset = replace(preset, effects=tuple(
        replace(effect, parameters=tuple(reversed(effect.parameters)))
        for effect in preset.effects))
    root = tmp_path / 'library'
    root.mkdir()
    path = tmp_path / 'old.json'
    save_preset(path, preset, private_root=root,
                approval=capture_export_destination(path, private_root=root))
    old_bytes = path.read_bytes()
    existing = load_preset(path)
    expected = (gains[0] + .5, *gains[1:]) if adjust else gains

    def ready(dialog, entries, bypass, buttons, status):
        if adjust:
            key(entries[0], wx, wx.WXK_UP)
        buttons['preview'].handlers[wx.EVT_BUTTON](None)

    result = audio_effects.edit_graphic_equalizer(
        None, existing=existing, language=language, on_ready=ready)
    assert graphic_equalizer_settings(result.effects) == (expected, bypassed)
    if not adjust:
        assert result is existing and result.to_text() == existing.to_text()
    assert result.name == existing.name
    new = tmp_path / 'new.json'
    save_preset(new, result, private_root=root,
                approval=capture_export_destination(new, private_root=root))
    restored = load_preset(new)
    assert restored == result and path.read_bytes() == old_bytes
    editor = RoleEffectEditor('# Глава\r\nТочні слова.')
    before = editor.plan.scenes
    editor.apply_preset('Narrator', restored)
    reopened = RoleEffectEditor(editor.script())
    assert reopened.plan.scenes == before
    assert graphic_equalizer_settings(reopened.effects('Narrator')) == (expected, bypassed)

@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('retired_at', ['gain', 'bypass'])
def test_preview_cancel_during_field_read_keeps_prior_preset(wx_peer, language, retired_at):
    wx, _ = wx_peer
    preset = graphic_equalizer_preset((2, 0, 0, 0, 0, 0, 0, 0, 0, 0), name='Retained')
    previous = preset.to_text()
    settlements = []
    def ready(dialog, entries, bypass, buttons, status):
        entries[0].ChangeValue('6')
        target = entries[0] if retired_at == 'gain' else bypass
        original_read, original_end = target.GetValue, dialog.EndModal
        def end(result):
            settlements.append(result)
            original_end(result)
        def read():
            value = original_read()
            dialog.EndModal(wx.ID_CANCEL)
            return value
        dialog.EndModal, target.GetValue = end, read
        buttons['preview'].handlers[wx.EVT_BUTTON](None)
        assert settlements == [wx.ID_CANCEL]
    assert audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                                                on_ready=ready) is None
    assert preset.to_text() == previous
    def reopen(dialog, entries, bypass, buttons, status):
        assert entries[0].GetValue() == '2'
        buttons['preview'].handlers[wx.EVT_BUTTON](None)
    assert audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                                                on_ready=reopen) is preset


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_preview_reads_one_snapshot_despite_nested_preview_reset_and_step(wx_peer, language):
    wx, _ = wx_peer
    preset = graphic_equalizer_preset((2, 3, 0, 0, 0, 0, 0, 0, 0, 0), name='Retained')
    previous = preset.to_text()
    settlements = []
    def ready(dialog, entries, bypass, buttons, status):
        entries[0].ChangeValue('6')
        original_read, original_end = entries[0].GetValue, dialog.EndModal
        nested = False
        def end(result):
            settlements.append(result)
            original_end(result)
        def read():
            nonlocal nested
            if not nested:
                nested = True
                buttons['reset'].handlers[wx.EVT_BUTTON](None)
                key(entries[1], wx, wx.WXK_UP)
                buttons['preview'].handlers[wx.EVT_BUTTON](None)
            return original_read()
        dialog.EndModal, entries[0].GetValue = end, read
        buttons['preview'].handlers[wx.EVT_BUTTON](None)
        assert settlements == [wx.ID_OK]
    result = audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                                                  on_ready=ready)
    assert graphic_equalizer_settings(result.effects) == ((6, 3, 0, 0, 0, 0, 0, 0, 0, 0), False)
    assert preset.to_text() == previous


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_failed_preview_settlement_allows_corrected_retry(wx_peer, language):
    wx, _ = wx_peer
    preset = graphic_equalizer_preset((2, 0, 0, 0, 0, 0, 0, 0, 0, 0), name='Retained')
    def ready(dialog, entries, bypass, buttons, status):
        entries[0].ChangeValue('bad')
        buttons['preview'].handlers[wx.EVT_BUTTON](None)
        assert dialog.IsModal() and status.focused
        entries[0].ChangeValue('4')
        buttons['preview'].handlers[wx.EVT_BUTTON](None)
    result = audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                                                  on_ready=ready)
    assert graphic_equalizer_settings(result.effects) == ((4, 0, 0, 0, 0, 0, 0, 0, 0, 0), False)

@pytest.mark.parametrize('language', ['en', 'uk'])
def test_reset_never_previews_partially_reset_fields(wx_peer, language):
    wx, _ = wx_peer
    preset = graphic_equalizer_preset((2, 3, 4, 0, 0, 0, 0, 0, 0, 0), name='Retained')
    original = preset.to_text()
    def ready(dialog, entries, bypass, buttons, status):
        setter = entries[0].ChangeValue
        def nested(value):
            setter(value)
            buttons['preview'].handlers[wx.EVT_BUTTON](None)
        entries[0].ChangeValue = nested
        buttons['reset'].handlers[wx.EVT_BUTTON](None)
        assert dialog.IsModal()
        assert all(entry.GetValue() == '0' for entry in entries)
        buttons['preview'].handlers[wx.EVT_BUTTON](None)
    result = audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                                                 on_ready=ready)
    assert graphic_equalizer_settings(result.effects) == ((0,) * 10, False)
    assert preset.to_text() == original


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_gain_step_never_previews_before_step_settles(wx_peer, language):
    wx, _ = wx_peer
    preset = graphic_equalizer_preset((2, 3, 0, 0, 0, 0, 0, 0, 0, 0), name='Retained')
    original = preset.to_text()
    def ready(dialog, entries, bypass, buttons, status):
        getter = entries[0].GetValue
        called = False
        def nested():
            nonlocal called
            if not called:
                called = True
                buttons['preview'].handlers[wx.EVT_BUTTON](None)
            return getter()
        entries[0].GetValue = nested
        key(entries[0], wx, wx.WXK_UP)
        assert dialog.IsModal() and entries[0].GetValue() == '2.5'
        buttons['preview'].handlers[wx.EVT_BUTTON](None)
    result = audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                                                 on_ready=ready)
    assert graphic_equalizer_settings(result.effects) == ((2.5, 3, 0, 0, 0, 0, 0, 0, 0, 0), False)
    assert preset.to_text() == original


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('operation', ['step-read', 'step-write', 'reset-write', 'reset-bypass'])
def test_dismissed_edit_stops_native_updates(wx_peer, language, operation):
    wx, _ = wx_peer
    preset = graphic_equalizer_preset((2, 3, 0, 0, 0, 0, 0, 0, 0, 0), name='Retained')
    original = preset.to_text()
    def ready(dialog, entries, bypass, buttons, status):
        late = []
        def guard(control, name):
            method = getattr(control, name)
            def checked(*args):
                if not dialog.IsModal():
                    late.append(name)
                return method(*args)
            setattr(control, name, checked)
        for control in (*entries, bypass, status):
            for name in ('ChangeValue', 'SetValue', 'SetFocus'):
                guard(control, name)
        target = bypass if operation == 'reset-bypass' else entries[0]
        name = 'GetValue' if operation == 'step-read' else 'SetValue' if target is bypass else 'ChangeValue'
        method = getattr(target, name)
        def retire(*args):
            value = method(*args)
            dialog.EndModal(wx.ID_CANCEL)
            return value
        setattr(target, name, retire)
        if operation.startswith('step'):
            key(entries[0], wx, wx.WXK_UP)
        else:
            buttons['reset'].handlers[wx.EVT_BUTTON](None)
        assert late == []
    assert audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                                                on_ready=ready) is None
    assert preset.to_text() == original
    def reopen(dialog, entries, bypass, buttons, status):
        assert entries[0].GetValue() == '2' and entries[1].GetValue() == '3'
        buttons['preview'].handlers[wx.EVT_BUTTON](None)
    assert audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                                                on_ready=reopen) is preset


@pytest.fixture
def outer_wx_peer(wx_peer, monkeypatch):
    """Use the real outer and inner editors with controlled native dispatch."""
    wx, dialogs = wx_peer

    class ListControl(Control):
        def __init__(self, *args, choices=(), **kwargs):
            super().__init__(*args, **kwargs)
            self.selection, self.items = -1, list(choices)

        def SetItems(self, items):
            self.items = list(items)

        def SetSelection(self, index):
            self.selection = index

        def GetSelection(self):
            return self.selection

    monkeypatch.setattr(Control, 'SetLabel', lambda self, value: setattr(self, 'label', value), raising=False)
    monkeypatch.setattr(wx.Dialog, 'SetSizer', lambda self, sizer: None, raising=False)
    wx.Choice = wx.ListBox = ListControl
    wx.NOT_FOUND = -1
    wx.EVT_CHOICE, wx.EVT_LISTBOX = 'choice', 'listbox'
    for flag in ('LEFT', 'RIGHT', 'TOP', 'LB_SINGLE', 'LB_HSCROLL', 'TE_MULTILINE'):
        setattr(wx, flag, 0)
    return wx, dialogs


def _click_outer(wx, buttons, action):
    buttons[action].handlers[wx.EVT_BUTTON](None)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_outer_apply_cancel_during_master_mix_read_returns_no_script(outer_wx_peer, tmp_path, language):
    wx, _ = outer_wx_peer
    original = '[effect Narrator gain gain_db=-3]\nExact words.'
    editor = RoleEffectEditor(original)
    before = editor.script()
    mix_before = editor.master_mix
    settlements = []

    def ready(dialog, controls, buttons, status):
        mix = controls['master_mix']
        mix.ChangeValue('0.4')
        read, end = mix.GetValue, dialog.EndModal

        def settle(result):
            settlements.append(result)
            end(result)

        def cancelled_read():
            value = read()
            dialog.EndModal(wx.ID_CANCEL)
            return value

        dialog.EndModal, mix.GetValue = settle, cancelled_read
        _click_outer(wx, buttons, 'accept')

    assert audio_effects.show_effect_editor(None, editor, private_root=tmp_path,
                                            on_ready=ready, language=language) is None
    assert settlements == [wx.ID_CANCEL]
    assert editor.script() == before and editor.master_mix == mix_before
    assert RoleEffectEditor(original).script() == before


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_outer_apply_rejects_nested_apply_and_remove_during_mix_read(outer_wx_peer, tmp_path, language):
    wx, _ = outer_wx_peer
    original = '[effect Narrator gain gain_db=-3]\nExact words.'
    editor = RoleEffectEditor(original)
    before = editor.effects('Narrator')
    settlements = []

    def ready(dialog, controls, buttons, status):
        mix = controls['master_mix']
        mix.ChangeValue('0.4')
        read, end = mix.GetValue, dialog.EndModal
        nested = False

        def settle(result):
            settlements.append(result)
            end(result)

        def nested_read():
            nonlocal nested
            if not nested:
                nested = True
                _click_outer(wx, buttons, 'remove')
                _click_outer(wx, buttons, 'accept')
            return read()

        dialog.EndModal, mix.GetValue = settle, nested_read
        _click_outer(wx, buttons, 'accept')

    script = audio_effects.show_effect_editor(None, editor, private_root=tmp_path,
                                              on_ready=ready, language=language)
    assert settlements == [wx.ID_OK]
    path = tmp_path / 'draft.txt'
    path.write_text(script, encoding='utf-8')
    reopened = RoleEffectEditor(path.read_text(encoding='utf-8'))
    assert reopened.effects('Narrator') == before
    assert reopened.master_mix == .4 and reopened.plan.scenes == editor.plan.scenes


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_inner_preview_cannot_commit_outer_draft_before_explicit_apply(
        outer_wx_peer, tmp_path, monkeypatch, language):
    wx, _ = outer_wx_peer
    original = '[effect Narrator gain gain_db=-3]\nExact words.'
    editor = RoleEffectEditor(original)
    before = editor.script()
    configure = audio_effects.edit_graphic_equalizer
    outer = {}

    def real_configure(parent, *, existing, language):
        def inner_ready(dialog, entries, bypass, buttons, status):
            _click_outer(wx, outer['buttons'], 'accept')
            assert outer['dialog'].IsModal()
            entries[0].ChangeValue('2.5')
            _click_outer(wx, buttons, 'preview')
        return configure(parent, existing=existing, language=language, on_ready=inner_ready)

    monkeypatch.setattr(audio_effects, 'edit_graphic_equalizer', real_configure)

    def ready(dialog, controls, buttons, status):
        outer.update(dialog=dialog, buttons=buttons)
        _click_outer(wx, buttons, 'graphic_preset')
        assert dialog.IsModal() and editor.script() == before
        _click_outer(wx, buttons, 'apply_preset')
        _click_outer(wx, buttons, 'accept')

    script = audio_effects.show_effect_editor(None, editor, private_root=tmp_path,
                                              on_ready=ready, language=language)
    path = tmp_path / 'draft.txt'
    path.write_text(script, encoding='utf-8')
    reopened = RoleEffectEditor(path.read_text(encoding='utf-8'))
    assert graphic_equalizer_settings(reopened.effects('Narrator')) == ((2.5,) + (0,) * 9, False)
    assert reopened.plan.scenes == editor.plan.scenes and reopened.effects(None) == ()
    assert editor.original_script == original


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_outer_invalid_master_mix_allows_explicit_retry(outer_wx_peer, tmp_path, language):
    wx, _ = outer_wx_peer
    editor = RoleEffectEditor('Exact words.')

    def ready(dialog, controls, buttons, status):
        controls['master_mix'].ChangeValue('invalid')
        _click_outer(wx, buttons, 'accept')
        assert dialog.IsModal() and status.focused
        controls['master_mix'].ChangeValue('0.25')
        _click_outer(wx, buttons, 'accept')

    script = audio_effects.show_effect_editor(None, editor, private_root=tmp_path,
                                              on_ready=ready, language=language)
    assert RoleEffectEditor(script).master_mix == .25


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('level', ['graphic', 'outer'])
@pytest.mark.parametrize('accept', [False, True])
def test_effect_dialog_refuses_unconfirmed_native_closure(outer_wx_peer, tmp_path, language, level, accept):
    wx, _ = outer_wx_peer
    preset = graphic_equalizer_preset((2,) + (0,) * 9, name='Retained')
    source = '[effect Narrator gain gain_db=-3]\nExact words.'
    editor = RoleEffectEditor(source)
    original = preset.to_text()
    attempts = []

    def reject_cleanup(dialog, controls, buttons):
        def destroy():
            attempts.append('destroy')
            return False
        dialog.Destroy = destroy
        if accept:
            _click_outer(wx, buttons, 'preview' if level == 'graphic' else 'accept')
        else:
            dialog.EndModal(wx.ID_CANCEL)

    def open_dialog(failing):
        if level == 'graphic':
            def ready(dialog, entries, bypass, buttons, status):
                if failing:
                    reject_cleanup(dialog, entries, buttons)
                else:
                    assert entries[0].GetValue() == '2'
                    _click_outer(wx, buttons, 'preview')
            return audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                                                        on_ready=ready)
        def ready(dialog, controls, buttons, status):
            if failing:
                reject_cleanup(dialog, controls, buttons)
            else:
                _click_outer(wx, buttons, 'accept')
        return audio_effects.show_effect_editor(None, RoleEffectEditor(source), private_root=tmp_path,
                                                language=language, on_ready=ready)

    expected = ('The effect dialog did not confirm closure.' if language == 'en'
                else 'Закриття діалогу ефектів не підтверджено.')
    with pytest.raises(RuntimeError, match=expected):
        open_dialog(True)
    assert attempts == ['destroy']
    assert preset.to_text() == original and editor.script() == source
    reopened = open_dialog(False)
    if level == 'graphic':
        assert reopened is preset
    else:
        path = tmp_path / 'draft.txt'
        path.write_text(reopened, encoding='utf-8')
        assert RoleEffectEditor(path.read_text(encoding='utf-8')).script() == source


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('level', ['graphic', 'outer'])
@pytest.mark.parametrize('cleanup_mode', ['refuse', 'raise'])
def test_effect_dialog_preserves_primary_error_and_rejects_late_native_apply(
        outer_wx_peer, tmp_path, language, level, cleanup_mode):
    wx, _ = outer_wx_peer
    primary = LookupError('primary modal failure')
    late, cleanup_calls = [], []
    source = '[effect Narrator gain gain_db=-3]\nExact words.'
    editor = RoleEffectEditor(source)
    preset = graphic_equalizer_preset((2,) + (0,) * 9, name='Retained')
    original = preset.to_text()

    def fail(dialog, buttons):
        end = dialog.EndModal
        def settle(result):
            late.append(result)
            end(result)
        dialog.EndModal = settle
        def destroy():
            cleanup_calls.append('destroy')
            # The native modal failed before retiring its active flag.
            _click_outer(wx, buttons, 'preview' if level == 'graphic' else 'accept')
            if cleanup_mode == 'raise':
                raise OSError('cleanup failure')
            return False
        dialog.Destroy = destroy
        raise primary

    with pytest.raises(LookupError) as caught:
        if level == 'graphic':
            audio_effects.edit_graphic_equalizer(None, existing=preset, language=language,
                on_ready=lambda dialog, entries, bypass, buttons, status: fail(dialog, buttons))
        else:
            audio_effects.show_effect_editor(None, editor, private_root=tmp_path, language=language,
                on_ready=lambda dialog, controls, buttons, status: fail(dialog, buttons))
    assert caught.value is primary
    assert cleanup_calls == ['destroy'] and late == []
    prefix = ('Effect dialog cleanup also failed:' if language == 'en'
              else 'Також не вдалося закрити діалог ефектів:')
    assert any(note.startswith(prefix) for note in caught.value.__notes__)
    assert preset.to_text() == original and editor.script() == source


@pytest.fixture
def preset_file_peer(outer_wx_peer):
    wx, dialogs = outer_wx_peer
    selection = SimpleNamespace(path=None, mode='ok', destroys=[])

    def picker(parent, *args, **kwargs):
        def destroy():
            selection.destroys.append(selection.mode)
            if selection.mode == 'parent-cancel':
                parent.EndModal(wx.ID_CANCEL)
            return selection.mode != 'refuse'
        return SimpleNamespace(ShowModal=lambda: wx.ID_OK,
                               GetPath=lambda: str(selection.path), Destroy=destroy)

    wx.FileDialog = picker
    wx.FD_SAVE, wx.FD_OPEN, wx.FD_FILE_MUST_EXIST = 1, 2, 4
    return wx, dialogs, selection


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['refuse', 'parent-cancel', 'protect-cancel', 'approval-cancel'])
def test_preset_save_requires_live_parent_and_settled_picker(
        preset_file_peer, tmp_path, monkeypatch, language, boundary):
    from carr_library.audio.effect_editing import load_preset, save_preset
    from carr_library.research.export_file import capture_export_destination
    from carr_library.ui import export_destination

    wx, _, selection = preset_file_peer
    root = tmp_path / 'library'
    root.mkdir()
    target = tmp_path / 'saved.json'
    old = graphic_equalizer_preset((2,) + (0,) * 9, name='Original')
    save_preset(target, old, private_root=root,
                approval=capture_export_destination(target, private_root=root))
    before = target.read_bytes()
    selection.path = target
    source = '[effect Narrator gain gain_db=-3]\nExact words.'
    editor = RoleEffectEditor(source)
    observed = []
    parent = {}
    failing = True
    original_approval = export_destination.approve_export_destination

    def protect(path):
        assert path == target
        observed.append('protect')
        if failing and boundary == 'protect-cancel':
            parent['dialog'].EndModal(wx.ID_CANCEL)

    def approve(dialog, path, *, private_root):
        observed.append('approval')
        def confirm(owner, destination):
            assert owner is dialog and destination == target
            observed.append('confirm')
            if failing and boundary == 'approval-cancel':
                dialog.EndModal(wx.ID_CANCEL)
            return True
        return original_approval(dialog, path, private_root=private_root, confirm=confirm)

    monkeypatch.setattr(export_destination, 'approve_export_destination', approve)

    def ready(dialog, controls, buttons, status):
        parent['dialog'] = dialog
        controls['preset_name'].ChangeValue('Replacement')
        _click_outer(wx, buttons, 'save_preset')
        if failing and boundary == 'refuse':
            assert dialog.IsModal()
            assert status.GetValue() == studio_text(language, 'The effect dialog did not confirm closure.')
        if dialog.IsModal():
            dialog.EndModal(wx.ID_CANCEL)

    selection.mode = boundary if boundary in ('refuse', 'parent-cancel') else 'ok'
    assert audio_effects.show_effect_editor(None, editor, private_root=root,
                                            protect_destination=protect, on_ready=ready,
                                            language=language) is None
    assert target.read_bytes() == before and load_preset(target) == old
    expected = {'refuse': [], 'parent-cancel': [], 'protect-cancel': ['protect'],
                'approval-cancel': ['protect', 'approval', 'confirm']}[boundary]
    assert observed == expected and len(selection.destroys) == 1
    assert editor.script() == source

    # A new explicit action may replace the same approved file normally.
    failing = False
    selection.mode = 'ok'
    observed.clear()
    assert audio_effects.show_effect_editor(None, editor, private_root=root,
                                            protect_destination=protect, on_ready=ready,
                                            language=language) is None
    assert observed[:3] == ['protect', 'approval', 'confirm']
    assert observed[3:] and all(event == 'protect' for event in observed[3:])
    restored = load_preset(target)
    assert restored.name == 'Replacement' and restored.effects == editor.effects('Narrator')
    assert editor.script() == source


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['refuse', 'parent-cancel'])
def test_preset_load_requires_settled_picker_without_revoking_prior_review(
        preset_file_peer, tmp_path, monkeypatch, language, boundary):
    from carr_library.audio import effect_editing
    from carr_library.research.export_file import capture_export_destination

    wx, _, selection = preset_file_peer
    root = tmp_path / 'library'
    root.mkdir()
    old_path, new_path = tmp_path / 'old.json', tmp_path / 'new.json'
    old = graphic_equalizer_preset((2,) + (0,) * 9, name='Prior')
    new = graphic_equalizer_preset((4,) + (0,) * 9, name='Replacement')
    for path, preset in ((old_path, old), (new_path, new)):
        effect_editing.save_preset(path, preset, private_root=root,
                                   approval=capture_export_destination(path, private_root=root))
    originals = [path.read_bytes() for path in (old_path, new_path)]
    read = effect_editing.load_preset
    seen = []
    def load(path):
        seen.append(path)
        return read(path)
    monkeypatch.setattr(effect_editing, 'load_preset', load)
    source = 'Exact words.'
    editor = RoleEffectEditor(source)

    def ready(dialog, controls, buttons, status):
        selection.mode, selection.path = 'ok', old_path
        _click_outer(wx, buttons, 'load_preset')
        assert buttons['apply_preset'].enabled and old.name in controls['preset_preview'].GetValue()
        selection.mode, selection.path = boundary, new_path
        _click_outer(wx, buttons, 'load_preset')
        assert seen == [old_path]
        if boundary == 'refuse':
            assert dialog.IsModal() and buttons['apply_preset'].enabled
            assert old.name in controls['preset_preview'].GetValue()
            _click_outer(wx, buttons, 'apply_preset')
            _click_outer(wx, buttons, 'accept')

    result = audio_effects.show_effect_editor(None, editor, private_root=root,
                                              on_ready=ready, language=language)
    if boundary == 'refuse':
        assert RoleEffectEditor(result).effects('Narrator') == old.effects
    else:
        assert result is None and editor.script() == source
    assert [path.read_bytes() for path in (old_path, new_path)] == originals

    def retry(dialog, controls, buttons, status):
        selection.mode, selection.path = 'ok', new_path
        _click_outer(wx, buttons, 'load_preset')
        _click_outer(wx, buttons, 'apply_preset')
        _click_outer(wx, buttons, 'accept')
    result = audio_effects.show_effect_editor(None, RoleEffectEditor(source), private_root=root,
                                              on_ready=retry, language=language)
    assert RoleEffectEditor(result).effects('Narrator') == new.effects
    assert seen == [old_path, new_path]
    assert [path.read_bytes() for path in (old_path, new_path)] == originals


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['refuse', 'parent-cancel'])
def test_builtin_picker_requires_settled_selection(preset_file_peer, tmp_path, language, boundary):
    from carr_library.audio.builtin_effect_presets import builtin_effect_presets
    from carr_library.audio.effect_editing import save_preset
    from carr_library.research.export_file import capture_export_destination

    wx, _, selection = preset_file_peer
    root = tmp_path / 'library'
    root.mkdir()
    target = tmp_path / 'prior.json'
    old = graphic_equalizer_preset((2,) + (0,) * 9, name='Prior review')
    save_preset(target, old, private_root=root,
                approval=capture_export_destination(target, private_root=root))
    before = target.read_bytes()
    selection.path = target
    mode = boundary
    settled, late = [], []

    def picker(parent, *args, **kwargs):
        def destroy():
            settled.append(mode)
            if mode == 'parent-cancel':
                parent.EndModal(wx.ID_CANCEL)
            return mode != 'refuse'
        return SimpleNamespace(ShowModal=lambda: wx.ID_OK, GetSelection=lambda: 0,
                               SetName=lambda label: None, Destroy=destroy)

    wx.SingleChoiceDialog = picker
    source = 'Exact words.'
    editor = RoleEffectEditor(source)

    def ready(dialog, controls, buttons, status):
        _click_outer(wx, buttons, 'load_preset')
        assert buttons['apply_preset'].enabled and old.name in controls['preset_preview'].GetValue()
        for control, name in ((controls['preset_preview'], 'ChangeValue'),
                              (controls['preset_name'], 'ChangeValue'),
                              (buttons['apply_preset'], 'Enable'), (status, 'SetFocus')):
            method = getattr(control, name)
            def checked(*args, method=method, name=name):
                if not dialog.IsModal():
                    late.append(name)
                return method(*args)
            setattr(control, name, checked)
        _click_outer(wx, buttons, 'builtin_preset')
        if boundary == 'refuse':
            assert dialog.IsModal() and buttons['apply_preset'].enabled
            assert old.name in controls['preset_preview'].GetValue()
            assert status.GetValue() == studio_text(language, 'The effect dialog did not confirm closure.')
            _click_outer(wx, buttons, 'apply_preset')
            _click_outer(wx, buttons, 'accept')
        else:
            assert late == []

    result = audio_effects.show_effect_editor(None, editor, private_root=root,
                                              on_ready=ready, language=language)
    if boundary == 'refuse':
        assert RoleEffectEditor(result).effects('Narrator') == old.effects
    else:
        assert result is None and editor.script() == source
    assert target.read_bytes() == before and settled == [boundary]
    mode = 'ok'

    def retry(dialog, controls, buttons, status):
        _click_outer(wx, buttons, 'builtin_preset')
        _click_outer(wx, buttons, 'apply_preset')
        _click_outer(wx, buttons, 'accept')

    script = audio_effects.show_effect_editor(None, RoleEffectEditor(source), private_root=root,
                                              on_ready=retry, language=language)
    draft = tmp_path / 'draft.txt'
    draft.write_text(script, encoding='utf-8')
    assert RoleEffectEditor(draft.read_text(encoding='utf-8')).effects('Narrator') == builtin_effect_presets()[0].effects
    assert target.read_bytes() == before and settled == [boundary, 'ok']


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['refuse', 'parent-cancel'])
def test_numeric_child_requires_settled_close_before_editing(outer_wx_peer, tmp_path, language, boundary):
    wx, _ = outer_wx_peer
    outer_class, text_control = wx.Dialog, wx.TextCtrl
    mode = boundary
    children = []
    parent = {}

    def dialog_factory(owner, *args, **kwargs):
        dialog = outer_class(owner, *args, **kwargs)
        if owner is parent.get('dialog') and owner is not None:
            children.append(mode)
            dialog.CreateSeparatedButtonSizer = lambda flags: Sizer()
            dialog.ShowModal = lambda: wx.ID_OK
            def destroy():
                if mode == 'parent-cancel':
                    owner.EndModal(wx.ID_CANCEL)
                return mode != 'refuse'
            dialog.Destroy = destroy
        return dialog

    def text_factory(owner, *args, **kwargs):
        # The existing gain field belongs only to the actual numeric child.
        if owner.parent is parent.get('dialog') and parent.get('dialog') is not None:
            kwargs['value'] = '-6'
        return text_control(owner, *args, **kwargs)

    wx.Dialog, wx.TextCtrl = dialog_factory, text_factory
    wx.OK, wx.CANCEL = 1, 2
    source = '[effect Narrator gain gain_db=-3]\nExact words.'
    editor = RoleEffectEditor(source)
    old = editor.effects('Narrator')

    def ready(dialog, controls, buttons, status):
        parent['dialog'] = dialog
        _click_outer(wx, buttons, 'edit')
        assert editor.effects('Narrator') == old
        if mode == 'refuse':
            assert status.GetValue() == studio_text(language, 'The effect dialog did not confirm closure.')
        if dialog.IsModal():
            dialog.EndModal(wx.ID_CANCEL)

    assert audio_effects.show_effect_editor(None, editor, private_root=tmp_path,
                                              on_ready=ready, language=language) is None
    assert editor.script() == source and children == [boundary]
    mode = 'ok'

    def retry(dialog, controls, buttons, status):
        parent['dialog'] = dialog
        _click_outer(wx, buttons, 'edit')
        _click_outer(wx, buttons, 'accept')

    script = audio_effects.show_effect_editor(None, editor, private_root=tmp_path,
                                              on_ready=retry, language=language)
    draft = tmp_path / 'draft.txt'
    draft.write_text(script, encoding='utf-8')
    reopened = RoleEffectEditor(draft.read_text(encoding='utf-8'))
    assert reopened.effects('Narrator') == (Effect('gain', (('gain_db', -6),)),)
    assert reopened.plan.scenes == editor.plan.scenes and children == [boundary, 'ok']


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['refuse', 'parent-cancel'])
def test_effect_kind_selection_refusal_never_opens_numeric_child(outer_wx_peer, tmp_path, monkeypatch,
                                                               language, boundary):
    wx, _ = outer_wx_peer
    numeric = []

    def picker(parent, *args, **kwargs):
        def destroy():
            if boundary == 'parent-cancel':
                parent.EndModal(wx.ID_CANCEL)
            return boundary != 'refuse'
        return SimpleNamespace(ShowModal=lambda: wx.ID_OK, GetStringSelection=lambda: 'gain',
                               SetName=lambda label: None, Destroy=destroy)

    wx.SingleChoiceDialog = picker
    def unexpected(*args, **kwargs):
        numeric.append(True)
        return Effect('gain', (('gain_db', -4),))
    monkeypatch.setattr(audio_effects, 'edit_effect_parameters', unexpected)
    source = 'Exact words.'
    editor = RoleEffectEditor(source)

    def ready(dialog, controls, buttons, status):
        _click_outer(wx, buttons, 'add')
        assert numeric == [] and editor.script() == source
        if dialog.IsModal():
            assert status.GetValue() == studio_text(language, 'The effect dialog did not confirm closure.')
            dialog.EndModal(wx.ID_CANCEL)

    assert audio_effects.show_effect_editor(None, editor, private_root=tmp_path,
                                              on_ready=ready, language=language) is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['approval', 'stage', 'modal-stage'])
def test_preset_writer_revalidates_review_at_publication_checkpoints(
        preset_file_peer, tmp_path, monkeypatch, language, boundary):
    from carr_library.audio.effect_editing import load_preset, save_preset
    from carr_library.research import export_file
    from carr_library.ui import export_destination

    wx, _, selection = preset_file_peer
    root = tmp_path / 'library'
    root.mkdir()
    target = tmp_path / 'saved.json'
    old = graphic_equalizer_preset((2,) + (0,) * 9, name='Original')
    save_preset(target, old, private_root=root,
                approval=export_file.capture_export_destination(target, private_root=root))
    before = target.read_bytes()
    selection.path = target
    source = '[effect Narrator gain gain_db=-3]\nExact words.'
    editor = RoleEffectEditor(source)
    parent = {}
    failing, retired = True, False
    settlements = []
    original_approval = export_destination.approve_export_destination
    original_stage = export_file.NamedTemporaryFile
    error = 'Retired preset review.'

    def retire():
        nonlocal retired
        retired = True
        if boundary == 'modal-stage':
            parent['dialog'].EndModal(wx.ID_CANCEL)

    def protect(path):
        assert path == target
        if retired:
            raise ValueError(error)

    def approve(dialog, path, *, private_root):
        def confirm(owner, destination):
            assert owner is dialog and destination == target
            if failing and boundary == 'approval':
                retire()
            return True
        return original_approval(dialog, path, private_root=private_root, confirm=confirm)

    def stage(*args, **kwargs):
        result = original_stage(*args, **kwargs)
        if failing and boundary in ('stage', 'modal-stage'):
            retire()
        return result

    monkeypatch.setattr(export_destination, 'approve_export_destination', approve)
    monkeypatch.setattr(export_file, 'NamedTemporaryFile', stage)

    def ready(dialog, controls, buttons, status):
        parent['dialog'] = dialog
        controls['preset_name'].ChangeValue('Replacement')
        _click_outer(wx, buttons, 'save_preset')
        settlements.append(status.GetValue())
        if dialog.IsModal():
            dialog.EndModal(wx.ID_CANCEL)

    assert audio_effects.show_effect_editor(None, editor, private_root=root,
                                            protect_destination=protect, on_ready=ready,
                                            language=language) is None
    assert retired and target.read_bytes() == before and load_preset(target) == old
    assert not list(tmp_path.glob('.research-export-*')) and editor.script() == source
    if boundary != 'modal-stage':
        assert settlements[-1] == error
    else:
        assert settlements[-1] == studio_text(language, 'Choose a role or master and an effect to edit.')

    failing, retired = False, False
    assert audio_effects.show_effect_editor(None, editor, private_root=root,
                                            protect_destination=protect, on_ready=ready,
                                            language=language) is None
    reopened = load_preset(target)
    assert reopened.name == 'Replacement' and reopened.effects == editor.effects('Narrator')
    assert not list(tmp_path.glob('.research-export-*')) and editor.script() == source


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('retirement', ['approval', 'stage'])
def test_studio_preset_publication_revalidates_current_review(preset_file_peer, tmp_path, monkeypatch,
                                                         language, retirement):
    from carr_library.audio.effect_editing import load_preset, save_preset
    from carr_library.audio.production import parse_script
    from carr_library.research import export_file
    from carr_library.ui import export_destination
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController

    wx, _, selection = preset_file_peer
    root = tmp_path / 'library'
    root.mkdir()
    source = '[effect Narrator gain gain_db=-3]\nТочні слова.'
    controller = StudioController(private_root=root)
    controller.new(source, input_kind='script')
    controller.save_in_library()
    project = controller.project_path
    project_before = project.read_bytes()
    target = tmp_path / 'preset.json'
    previous = graphic_equalizer_preset((2,) + (0,) * 9, name='Prior review')
    save_preset(target, previous, private_root=root,
                approval=export_file.capture_export_destination(target, private_root=root))
    before = target.read_bytes()
    selection.path = target
    errors, refreshed, messages, status_text = [], [], [], []
    native = SimpleNamespace(value=source, SetFocus=lambda: None)
    window = SimpleNamespace(controller=controller, closed=False, busy=False, close_pending=False,
                             dialog=object(), parent=SimpleNamespace(ui_language=language),
                             _script_dirty=False, _save_edit_generation=0, _job_token=object(),
                             _error=errors.append, _message=lambda message, **kwargs: messages.append(message),
                             script=native)
    newer = source + '\nНовий текст.'
    failing = True
    events = []

    def retire():
        events.append(retirement)
        native.value = newer
        window._script_dirty = True
        window._save_edit_generation += 1

    def capture():
        if window._script_dirty:
            controller.edit_script(native.value)
            window._script_dirty = False

    def refresh():
        refreshed.append(True)
        native.value = controller.script
        window._script_dirty = False

    window._capture, window._refresh_text = capture, refresh
    original_approval = export_destination.approve_export_destination

    def approve(dialog, path, *, private_root):
        def confirm(owner, destination):
            assert owner is dialog and destination == target
            if failing and retirement == 'approval':
                retire()
            return True
        return original_approval(dialog, path, private_root=private_root, confirm=confirm)

    monkeypatch.setattr(export_destination, 'approve_export_destination', approve)
    original_stage = export_file.NamedTemporaryFile

    def stage(*args, **kwargs):
        result = original_stage(*args, **kwargs)
        if failing and retirement == 'stage':
            retire()
        return result

    monkeypatch.setattr(export_file, 'NamedTemporaryFile', stage)
    real_editor = audio_effects.show_effect_editor

    def open_editor(parent, editor, **kwargs):
        def ready(dialog, controls, buttons, status):
            controls['preset_name'].ChangeValue('Replacement')
            _click_outer(wx, buttons, 'save_preset')
            status_text.append(status.GetValue())
            dialog.EndModal(wx.ID_CANCEL)
        return real_editor(parent, editor, on_ready=ready, **kwargs)

    monkeypatch.setattr(audio_effects, 'show_effect_editor', open_editor)
    AudioStudioDialog.add_effect(window)
    assert events == [retirement]
    assert target.read_bytes() == before and load_preset(target) == previous
    assert project.read_bytes() == project_before and not list(tmp_path.glob('.research-export-*'))
    assert native.value == newer and window._script_dirty and not refreshed and not messages
    assert controller.script == source and not controller.draft.edits
    assert not errors
    assert 'changed' in status_text[-1] if language == 'en' else 'змінив' in status_text[-1]

    # An explicit fresh review after capturing the new draft may save normally.
    failing = False
    AudioStudioDialog.add_effect(window)
    restored = load_preset(target)
    assert restored.name == 'Replacement' and restored.effects == (Effect('gain', (('gain_db', -3),)),)
    assert controller.script == newer and controller.draft.source_text == source
    assert not window._script_dirty and not errors and events == [retirement]
    controller.save()
    reopened = StudioController(private_root=root).open(project)
    assert reopened.draft.source_text == source
    assert parse_script(reopened.script).scenes == parse_script(newer).scenes
