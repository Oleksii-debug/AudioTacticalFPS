"""Bilingual ordered OCR selector contracts; fake wx, no Windows/NVDA verdict."""
import ast
from concurrent.futures import Future
from pathlib import Path
from string import Formatter
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import re
import sys

import pytest
from carr_library.extract.page_ocr import Config
from carr_library.extract.pinned_tessdata import POLICY
from carr_library.ui import ocr_language_dialog as ui
from carr_library.ui.ocr_selector_labels import OCR_UK
from carr_library.ui.studio_dialog_language import dialog_translator, accessible_caption


STATIC_LABELS = tuple(key for key in list(OCR_UK)[:list(OCR_UK).index('Stop model verification')+1] if key != 'Continue with available text')


def expected(language, key, **values):
    template = OCR_UK[key] if language == 'uk' else key
    return template.format(**values) if values else template


def owner(language):
    return SimpleNamespace(GetParent=lambda: SimpleNamespace(ui_language=language))


@pytest.mark.parametrize('key', tuple(OCR_UK))
def test_translation_template_preserves_fields_and_opaque_values(key):
    def fields(text):
        return sorted((field, spec, conv) for _, field, spec, conv in Formatter().parse(text)
                      if field is not None)
    assert fields(key) == fields(OCR_UK[key])
    values = {field: 1024001 if field in ('count', 'size') else 'Дані {literal} / Ω 0123456789'
              for field, _, _ in fields(key)}
    for language in ('en', 'uk'):
        view = ui.OcrOptionsActions()
        view._translate = dialog_translator(owner(language), OCR_UK)
        result = view._t(key, **values)
        assert result == expected(language, key, **values)
        assert result.strip()
        if language == 'uk':
            assert result != expected('en', key, **values)
    for value in values.values():
        if isinstance(value, str):
            assert value in result


class Widget:
    created = []

    def __init__(self, parent=None, *args, **kwargs):
        self.parent = parent
        self.label = kwargs.get('label', args[1] if len(args) > 1 else None)
        self.title = kwargs.get('title')
        self.name = None
        self.choices = list(kwargs.get('choices', []))
        self.items = []
        self.pages = []
        self.value = kwargs.get('value', '')
        self.selection = -1
        self.enabled = True
        self.focused = False
        self.bindings = []
        Widget.created.append(self)

    def SetName(self, value): self.name = value
    def SetLabel(self, value): self.label = value
    def SetValue(self, value): self.value = value
    def GetValue(self): return self.value
    def SetItems(self, items): self.items = list(items)
    def GetSelection(self): return self.selection
    def SetSelection(self, index): self.selection = index
    def SetFocus(self): self.focused = True
    def Enable(self): self.enabled = True
    def Disable(self): self.enabled = False
    def Bind(self, event, handler): self.bindings.append((event, handler))
    def GetParent(self): return self.parent
    def AddPage(self, page, caption): self.pages.append(caption)
    def Destroy(self): return True
    def __getattr__(self, name):
        if name in ('Add', 'AddGrowableCol', 'AddStretchSpacer', 'SetScrollRate', 'Wrap', 'SetSizer',
                    'SetMinSize', 'SetDefault', 'FitInside'):
            return lambda *a, **kw: None
        raise AttributeError(name)


class Dialog(Widget):
    pass


@pytest.fixture
def fake_wx(monkeypatch):
    Widget.created = []
    pending = []
    wx = SimpleNamespace(Dialog=Dialog, CallAfter=pending.append, ID_OK=1, ID_CANCEL=2,
                         YES=3, NO=4, YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32,
                         DD_DEFAULT_STYLE=64, DD_DIR_MUST_EXIST=128)
    for name in ('ScrolledWindow', 'BoxSizer', 'StaticText', 'Button', 'TextCtrl', 'Notebook', 'Panel',
                 'ListBox', 'FlexGridSizer', 'Choice', 'CheckBox'):
        setattr(wx, name, Widget)
    for i, name in enumerate(('VERTICAL', 'HORIZONTAL', 'EXPAND', 'ALL', 'LEFT', 'RIGHT', 'BOTTOM',
                              'ALIGN_CENTER_VERTICAL', 'DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER',
                              'TE_MULTILINE', 'TE_READONLY'), 8):
        setattr(wx, name, 1 << i)
    for event in ('EVT_BUTTON', 'EVT_TEXT', 'EVT_LISTBOX_DCLICK', 'EVT_CHOICE'):
        setattr(wx, event, event)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    wx.pending = pending
    return wx


def all_captions():
    return {value for widget in Widget.created
            for value in [widget.label, widget.title, widget.name, *widget.choices, *(widget.pages if isinstance(widget.pages, list) else [])]
            if isinstance(value, str)}


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('key', STATIC_LABELS)
def test_native_factory_routes_each_caption_through_locale(fake_wx, language, key):
    view = ui.create_ocr_dialog(owner(language))
    try:
        assert expected(language, key) in all_captions()
        assert view.filter.focused and not view.ok.enabled
        assert len(fake_wx.pending) == 1
    finally:
        view.Destroy()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('attribute,key', [
    ('pages', 'OCR languages and offline model packs'), ('filter', 'Filter installed languages and scripts'),
    ('available', 'Installed recognition models'), ('chosen', 'Selected models in recognition order'),
    ('model_source', 'Model source'), ('profile', 'Verification policy'), ('presets', 'Recognition presets'),
    ('automatic', 'Automatic language review within selected models'),
    ('orientation', 'Check page orientation with the installed OSD model'),
    ('rotation', 'Manual OCR rotation (clockwise degrees)'),
    ('status', 'OCR model status and validation'), ('pack_installed', 'Existing reviewed pack folder'),
    ('pack_digest', 'Independently recorded manifest SHA256')])
def test_native_control_spoken_name_is_localized_without_mnemonic(fake_wx, language, attribute, key):
    view = ui.create_ocr_dialog(owner(language))
    try:
        name = getattr(view, attribute).name
        assert name == expected(language, key)
        assert '&' not in name
    finally:
        view.Destroy()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('angle', [0, 90, 180, 270])
def test_manual_rotation_factory_has_explicit_clockwise_choices_and_initial_selection(fake_wx, language, angle):
    initial = Config(rotation_clockwise=angle)
    view = ui.create_ocr_dialog(owner(language), initial)
    try:
        assert view.rotation.GetSelection() == (0, 90, 180, 270).index(angle)
        assert view.rotation.choices == [expected(language, key) for key in (
            '0 degrees; keep source orientation', '90 degrees clockwise',
            '180 degrees clockwise', '270 degrees clockwise')]
        assert expected(language, '&Manual OCR rotation (clockwise degrees)') in all_captions()
        assert expected(language, 'This explicit rotation applies to every scanned page in the import. '
            'Use a separate import for differently oriented scans. Originals remain unchanged; text still requires review.') in all_captions()
        assert view.initial is initial and view.result is None
    finally:
        view.Destroy()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('profile,policy', [('installed', 'default'), ('fast', 'default'), ('best', 'default'),
                                           ('installed', POLICY), ('fast', POLICY)])
def test_profile_choice_display_does_not_change_config_identity(fake_wx, language, profile, policy):
    initial = Config(languages='eng+ukr', model_profile=profile, model_policy=policy)
    view = ui.create_ocr_dialog(owner(language), initial)
    try:
        assert view.initial is initial
        assert view.selected_codes == ['eng', 'ukr']
        assert view.model_source.GetSelection() == ui.MODEL_PROFILES.index(profile)
        assert view.profile.GetSelection() == (0 if policy == 'default' else 1)
        assert view.model_source.choices == [expected(language, k) for k in
            ('Bundled or system models', 'Managed Fast models', 'Managed Best models')]
        assert view.profile.choices == [expected(language, k) for k in
            ('Selected models (identity recorded during import)', 'Pinned tessdata_fast: English, Ukrainian and Slovak')]
    finally:
        view.Destroy()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_dialog_mnemonics_are_unique_and_english_keys_retained_except_rescan(fake_wx, language):
    view = ui.create_ocr_dialog(owner(language))
    try:
        found = [re.search(r'&([A-Za-z])', widget.label).group(1).upper()
                 for widget in Widget.created if isinstance(widget.label, str)
                 and re.search(r'&([A-Za-z])', widget.label)]
        assert len(found) == len(set(found)) == 12
        assert set(found) == set('FARUDPSELOCM')  # existing shortcuts and explicit manual rotation
    finally:
        view.Destroy()


def test_locale_is_captured_per_dialog_and_reopening_uses_new_owner_language(fake_wx):
    parent = SimpleNamespace(ui_language='uk')
    first = ui.create_ocr_dialog(parent)
    parent.ui_language = 'en'
    second = ui.create_ocr_dialog(parent)
    try:
        assert first.title == OCR_UK['Text recognition languages']
        assert second.title == 'Text recognition languages'
        assert first._t('Use settings') == OCR_UK['Use settings']
        assert second._t('Use settings') == 'Use settings'
        assert parent.ui_language == 'en'
    finally:
        first.Destroy(); second.Destroy()


def make_view(language, fake_wx):
    v = ui.OcrOptionsActions()
    v._translate = dialog_translator(owner(language), OCR_UK)
    v.busy = v.closed = False
    v.cancel_event = Event()
    v.initial = SimpleNamespace(model_profile='installed')
    v.catalog = None
    v.visible_codes = ()
    v.active_pack = None
    v.ok = Widget(); v.rescan_button = Widget(); v.profile = Widget(); v.automatic = Widget()
    v.rotation = Widget()
    v.available = Widget(); v.chosen = Widget(); v.filter = Widget(); v.presets = Widget(); v.status = Widget()
    v.pack_stop = Widget(); v.pack_controls = [Widget()]
    v.selected_codes = ['eng']; v.preset_root = None
    v.executor = SimpleNamespace(submit=Mock())
    return v


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('integrity,codes,profile,integrity_message', [
    ('system_installation', ('eng',), 'installed', 'System-installed models; publisher authenticity is not verified here.'),
    ('verified_managed_profile', ('eng',), 'fast', 'Selected managed model profile and license checks passed.'),
    ('verified_managed_profile', (), 'best', 'No models are installed in this managed profile. Use the shared model manager.'),
    ('verified_model_pack', ('eng',), 'installed', 'Selected offline pack model and license SHA256 checks passed.'),
    ('portable_sha256', ('eng',), 'installed', 'Portable model inventory and SHA256 checks passed.'),
    ('unavailable', (), 'installed', None)])
@pytest.mark.parametrize('preset_error', [False, True])
def test_rescan_feedback_and_button_use_locale(fake_wx, language, integrity, codes, profile, integrity_message, preset_error):
    view = make_view(language, fake_wx)
    view.initial.model_profile = profile
    view.filter_models = Mock(); view._show_selected = Mock()
    diagnostic = 'Невідомий diagnostic {x} Ω'
    view._presets = Mock(return_value=diagnostic if preset_error else None)
    f = Future(); view.executor.submit.return_value = f
    view.rescan()
    assert view.status.value == expected(language, 'Checking the selected local OCR engine and its installed models…')
    catalog = SimpleNamespace(model_profile=profile, integrity=integrity, codes=codes, selectable=codes,
                              engine_version='OCR Ω 5.5')
    f.set_result(catalog); fake_wx.pending.pop()()
    if integrity_message is None:
        assert view.ok.label == expected(language, 'Continue with available text')
        assert expected(language, 'No local OCR engine was found. Native text can still be imported; scanned pages will remain for review. No model was downloaded.') in view.status.value
    else:
        assert view.ok.label == expected(language, 'Use settings')
        assert 'OCR Ω 5.5' in view.status.value
        assert expected(language, integrity_message) in view.status.value
    if preset_error:
        assert diagnostic in view.status.value
    assert view.ok.enabled and view.catalog is catalog


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['scan-submit', 'scan-worker', 'pack-submit', 'pack-worker', 'scan-cancel', 'pack-cancel'])
def test_async_errors_and_cancel_are_localized_without_mutating_diagnostic(fake_wx, language, mode):
    view = make_view(language, fake_wx)
    diagnostic = 'raw Ω {path} 123'
    future = Future()
    if mode.endswith('submit'):
        view.executor.submit.side_effect = RuntimeError(diagnostic)
    else:
        view.executor.submit.return_value = future
    if mode.startswith('scan'):
        view.rescan()
    else:
        view._pack_job('Checking the saved OCR model binding…', lambda: None, Mock(), activation=True)
    if mode.endswith('worker'):
        future.set_exception(ValueError(diagnostic)); fake_wx.pending.pop()()
    if mode.endswith('cancel'):
        view.stop_pack(); future.set_result(None); fake_wx.pending.pop()()
    if mode == 'scan-cancel':
        assert expected(language, 'OCR model check was cancelled.') in view.status.value
    elif mode == 'pack-cancel':
        assert view.status.value == expected(language, 'Pack verification was cancelled. The current OCR selection is unchanged.')
    elif mode.startswith('scan'):
        assert view.status.value == expected(language, 'Model check did not complete: {error} Use Rescan after correcting the installation.', error=diagnostic)
    else:
        key = 'OCR pack operation could not start: {error}' if mode.endswith('submit') else 'OCR pack operation did not complete: {error}'
        assert view.status.value == expected(language, key, error=diagnostic)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_order_filter_and_saved_preset_names_preserve_model_identifiers(fake_wx, monkeypatch, language, tmp_path):
    view = make_view(language, fake_wx)
    view.preset_root = tmp_path
    view.catalog = SimpleNamespace(selectable=('eng','ukr','slk'), matching=lambda query: ('ukr',))
    monkeypatch.setattr(ui, 'model_label', lambda code: 'Model {'+code+'}')
    monkeypatch.setattr(ui, 'load_presets', lambda root: ({'name':'Мій {preset}', 'languages':'ukr', 'model_policy':'default', 'orientation':False},))
    view.filter_models(object())
    assert view.status.value == expected(language, '{count} installed recognition models match the filter.', count=1)
    view.add_model()
    assert view.status.value == expected(language, '{model} added. Order is the recognition priority.', model='Model {ukr}')
    assert view.selected_codes == ['eng','ukr']
    view.move_model(-1)
    assert view.selected_codes == ['ukr','eng']
    assert view.status.value == expected(language, 'Recognition priority updated.')
    view.remove_model()
    assert view.selected_codes == ['eng']
    assert view.status.value == expected(language, '{model} removed from this choice.', model='Model {ukr}')
    view.selected_codes = ['deu']; view._show_selected(0)
    assert 'Model {deu}' in view.chosen.items[0] and expected(language, '; not currently installed') in view.chosen.items[0]
    view._presets()
    assert view.preset_items[-1][0] == expected(language, 'Saved: {name}', name='Мій {preset}')
    assert view.preset_items[-1][2] == 'Мій {preset}'
    assert view.preset_items[1][0] == expected(language, 'Ukrainian')
    assert view.preset_items[1][1]['languages'] == 'ukr'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_modal_preset_and_directory_captions_without_writes(fake_wx, monkeypatch, language, tmp_path):
    view = make_view(language, fake_wx)
    view.preset_root = tmp_path
    view.catalog = SimpleNamespace(integrity='system_installation')
    view.current_config = Mock(return_value=Config())
    shown = []
    class Entry:
        def __init__(self, parent, message, title): shown.append((message,title))
        def ShowModal(self): return fake_wx.ID_OK
        def GetValue(self): return 'test'
        def Destroy(self): pass
    fake_wx.TextEntryDialog = Entry
    fake_wx.MessageBox = lambda message,title,*a: (shown.append((message,title)),fake_wx.NO)[1]
    store = Mock(side_effect=FileExistsError('duplicate'))
    delete = Mock()
    monkeypatch.setattr(ui,'store_preset',store); monkeypatch.setattr(ui,'delete_preset',delete)
    view.save_preset()
    assert shown[0] == (expected(language, 'Name this ordered language selection.'), expected(language, 'Save OCR preset'))
    assert shown[1] == (expected(language, 'Replace the saved preset with this name?'), expected(language, 'Replace OCR preset'))
    assert store.call_count == 1
    view.preset_items = (('saved',{},'test'),); view.presets.SetSelection(0)
    view.remove_preset()
    assert shown[2] == (expected(language, 'Delete this saved OCR preset? Existing import plans keep their settings.'), expected(language, 'Delete OCR preset'))
    delete.assert_not_called()
    class Picker:
        def __init__(self,parent,message,**kw): shown.append(message)
        def ShowModal(self): return fake_wx.ID_CANCEL
        def Destroy(self): pass
    fake_wx.DirDialog = Picker
    view.choose_pack_directory('pack_installed')
    view.choose_pack_directory('pack_installed',new=True)
    assert shown[-2:] == [expected(language,'Choose a local model folder'),expected(language,'Choose the parent folder')]


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_pack_receipts_retain_exact_paths_sha_and_counts(fake_wx, language):
    view = make_view(language,fake_wx)
    view.pack_source=Widget(value='source'); view.pack_prepared=Widget(value='new'); view.pack_codes=Widget(value='eng ukr')
    view.pack_profile=Widget(); view.pack_profile.SetSelection(0); view.pack_budget=Widget(value='128')
    view.pack_install_source=Widget(); view.pack_digest=Widget(); view.pack_installed=Widget(value='destination')
    view._pack_job=Mock()
    view.prepare_pack()
    ready=view._pack_job.call_args.args[2]
    path='D:/Моделі/{literal}'; digest='a'*64
    ready(SimpleNamespace(path=path,models=('eng','ukr'),profile='fast',manifest_sha256=digest))
    assert path in view.status.value and digest in view.status.value
    assert view.status.value == expected(language, 'Prepared {count} verified {profile} models in {path}. Keep this manifest SHA256 separately: {digest}. The complete upstream license is included. Review the checksum, choose a new installation folder, then Install reviewed pack.', count=2,profile='fast',path=path,digest=digest)
    assert view.pack_digest.value==digest and view.pack_install_source.value==path
    view.install_pack()
    ready=view._pack_job.call_args.args[2]
    ready({'path':path,'manifest_sha256':digest,'models':2})
    assert view.status.value == expected(language, 'Installed {count} verified models in {path}. Choose Use verified pack to bind this directory and checksum to the OCR settings. The portable installation was not modified.', count=2,path=path)
    assert view.pack_installed.value==path and view.pack_digest.value==digest


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_unknown_diagnostic_and_closed_status_are_safe(fake_wx, language):
    view = make_view(language,fake_wx)
    raw='Foreign diagnostic Ω {unexpanded} 123'
    view.report(raw,focus=False)
    assert view.status.value==raw and not view.status.focused
    view.closed=True
    view.report('Cancel')
    assert view.status.value==raw and not view.status.focused


def test_translation_entries_are_reachable_in_exact_source():
    source=Path(ui.__file__).read_text(encoding='utf-8')
    literals={node.value for node in ast.walk(ast.parse(source)) if isinstance(node,ast.Constant) and isinstance(node.value,str)}
    assert set(OCR_UK)-literals == {'language','script','auxiliary'}
