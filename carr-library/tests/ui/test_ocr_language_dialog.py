"""Ordered language intent and async UI handlers; native/NVDA tested separately."""
from concurrent.futures import Future
from dataclasses import replace
from types import SimpleNamespace
from threading import Event
from unittest.mock import Mock
import sys

import pytest

from carr_library.extract.ocr_languages import LanguageCatalog, store_preset, FILENAME
from carr_library.extract.page_ocr import Config
from carr_library.ui.ocr_language_dialog import OcrOptionsActions


class Control:
    def __init__(self, value='', selection=-1):
        self.value, self.selection = value, selection
        self.items, self.enabled, self.focused = [], True, False

    def SetValue(self, value): self.value = value
    def GetValue(self): return self.value
    def SetSelection(self, index): self.selection = index
    def GetSelection(self): return self.selection
    def SetItems(self, items): self.items, self.selection = list(items), -1
    def SetFocus(self): self.focused = True
    def Enable(self): self.enabled = True
    def Disable(self): self.enabled = False
    def SetLabel(self, label): self.label = label


@pytest.fixture
def dialog(monkeypatch, tmp_path):
    pending = []
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_OK=1, CallAfter=lambda fn: pending.append(fn)))
    view = OcrOptionsActions()
    view.initial = Config(languages='eng', dpi=200, timeout=45)
    view.selected_codes = ['eng']
    view.catalog = LanguageCatalog(('eng', 'fra', 'ukr', 'slk', 'osd', 'script/Latin'),
                                   'tesseract 5.5.0', 'system_installation')
    view.busy = view.closed = False
    view.cancel_event = Event()
    view.result = None
    view.filter, view.available, view.chosen = Control(), Control(), Control()
    view.profile, view.orientation, view.presets = Control(selection=0), Control(False), Control()
    view.automatic = Control(False)
    view.rotation = Control(selection=0)
    view.status, view.ok, view.rescan_button = Control(), Control(), Control()
    view.preset_root = tmp_path
    view.EndModal = Mock()
    view.future = Future()
    view.executor = SimpleNamespace(submit=Mock(return_value=view.future))
    view.pending = pending
    view.filter_models()
    view._show_selected()
    view._presets()
    return view


def test_filter_does_not_drop_hidden_selected_models_and_order_reaches_real_config(dialog):
    dialog.filter.SetValue('French')
    dialog.filter_models(object())
    assert dialog.visible_codes == ('fra',)
    dialog.add_model()
    assert dialog.selected_codes == ['eng', 'fra']
    dialog.move_model(-1)
    assert dialog.selected_codes == ['fra', 'eng']
    dialog.filter.SetValue('nothing installed')
    dialog.filter_models(object())
    assert dialog.visible_codes == () and dialog.selected_codes == ['fra', 'eng']
    dialog.orientation.SetValue(True)
    dialog.accept()
    assert dialog.result == Config(languages='fra+eng', dpi=200, timeout=45, orientation=True)
    dialog.EndModal.assert_called_once_with(1)


@pytest.mark.parametrize('angle', [0, 90, 180, 270])
def test_explicit_clockwise_choice_is_saved_applied_and_accepted_without_auto_recovery(dialog, angle):
    dialog.rotation.SetSelection((0, 90, 180, 270).index(angle))
    selected = dialog.current_config()
    assert selected.rotation_clockwise == angle and not selected.orientation
    assert not selected.automatic_languages
    store_preset(dialog.preset_root, 'Turned scan', selected)
    store_preset(dialog.preset_root, 'Earlier upright', Config())
    dialog._presets()
    for name, expected in [('Turned scan', angle), ('Earlier upright', 0), ('Turned scan', angle)]:
        dialog.presets.SetSelection(next(i for i, row in enumerate(dialog.preset_items) if row[2] == name))
        dialog.apply_preset()
        assert dialog.current_config().rotation_clockwise == expected
    dialog.accept()
    assert dialog.result == selected
    dialog.EndModal.assert_called_once_with(1)


@pytest.mark.parametrize('selection', [-1, 4])
def test_invalid_manual_rotation_keeps_current_dialog_open(dialog, selection):
    dialog.rotation.SetSelection(selection)
    dialog.accept()
    assert dialog.result is None and dialog.initial.rotation_clockwise == 0
    assert 'clockwise degrees' in dialog.status.value and dialog.status.focused
    dialog.EndModal.assert_not_called()


def test_async_model_check_keeps_rotation_selection_without_premature_accept(dialog):
    dialog.rotation.SetSelection(3)
    dialog.rescan()
    assert not dialog.rotation.enabled
    dialog.accept()
    assert dialog.result is None and dialog.initial.rotation_clockwise == 0
    dialog.future.set_result(dialog.catalog)
    dialog.pending.pop(0)()
    assert dialog.rotation.enabled and dialog.rotation.GetSelection() == 3
    assert dialog.current_config().rotation_clockwise == 270


@pytest.mark.parametrize('profile', ['fast', 'best'])
def test_managed_profile_reuses_ordered_choice_and_resource_budgets(dialog, profile):
    dialog._set_model_profile(profile)
    dialog.catalog = replace(dialog.catalog, model_profile=profile, integrity='verified_managed_profile')
    dialog.selected_codes = ['script/Latin', 'ukr']
    config = dialog.current_config()
    assert config.model_profile == profile
    assert config.languages == 'script/Latin+ukr'
    assert config.dpi == 200 and config.timeout == 45
    assert config.model_pack_path is None


def test_managed_fast_pinned_policy_survives_reopening(dialog):
    from carr_library.extract.pinned_tessdata import POLICY
    dialog.initial = Config(languages='eng', model_profile='fast', model_policy=POLICY)
    dialog._set_model_profile('fast')
    dialog.catalog = replace(dialog.catalog, model_profile='fast', integrity='verified_managed_profile')
    dialog.profile.SetSelection(1)
    assert dialog.current_config() == dialog.initial


def test_changing_to_managed_profile_rechecks_models_off_ui_thread(dialog, monkeypatch):
    probe = Mock(return_value=dialog.catalog)
    monkeypatch.setattr('carr_library.ui.ocr_language_dialog.discover_languages', probe)
    dialog.model_source = Control(selection=1)
    dialog.change_model_profile()
    probe.assert_not_called()
    operation, = dialog.executor.submit.call_args.args
    assert operation is probe
    assert dialog.executor.submit.call_args.kwargs['model_profile'] == 'fast'
    assert dialog.busy and not dialog.profile.enabled
    dialog.EndModal.assert_not_called()


def test_unavailable_model_does_not_silently_fall_back_to_english(dialog):
    dialog.selected_codes = ['deu']
    dialog.accept()
    dialog.EndModal.assert_not_called()
    assert dialog.result is None and 'not installed: deu' in dialog.status.value
    assert dialog.status.focused


def test_empty_choice_invalid_pinned_profile_and_missing_osd_keep_dialog_open(dialog):
    dialog.selected_codes = []
    dialog.accept()
    assert 'at least one' in dialog.status.value
    dialog.selected_codes = ['fra']
    dialog.profile.SetSelection(1)
    dialog.accept()
    assert 'pinned' in dialog.status.value
    dialog.profile.SetSelection(0)
    dialog.catalog = LanguageCatalog(('eng', 'fra'), integrity='system_installation')
    dialog.orientation.SetValue(True)
    dialog.accept()
    assert 'OSD' in dialog.status.value
    dialog.EndModal.assert_not_called()


def test_saved_preset_reopens_with_order_and_missing_models_cannot_replace_current_choice(dialog):
    store_preset(dialog.preset_root, 'French first', Config(languages='fra+eng'))
    store_preset(dialog.preset_root, 'Not installed here', Config(languages='deu'))
    dialog._presets()
    dialog.presets.SetSelection(next(i for i, row in enumerate(dialog.preset_items) if row[2] == 'French first'))
    dialog.apply_preset()
    assert dialog.selected_codes == ['fra', 'eng']
    dialog.presets.SetSelection(next(i for i, row in enumerate(dialog.preset_items) if row[2] == 'Not installed here'))
    dialog.apply_preset()
    assert dialog.selected_codes == ['fra', 'eng']
    assert 'not installed' in dialog.status.value


def test_async_discovery_disables_accept_until_main_thread_receives_verified_result(dialog):
    catalog = dialog.catalog
    dialog.rescan()
    assert dialog.busy and not dialog.ok.enabled and not dialog.rescan_button.enabled
    dialog.accept()
    dialog.EndModal.assert_not_called()
    dialog.future.set_result(catalog)
    assert dialog.busy and not dialog.ok.enabled
    dialog.pending.pop(0)()
    assert not dialog.busy and dialog.ok.enabled and dialog.rescan_button.enabled
    assert 'publisher authenticity is not verified' in dialog.status.value


def test_destroyed_dialog_drops_late_native_discovery_result(dialog):
    catalog = dialog.catalog
    dialog.rescan()
    dialog.future.set_result(catalog)
    dialog.closed = True
    dialog.pending.pop(0)()
    assert not dialog.ok.enabled


def test_invalid_runtime_does_not_leave_previous_valid_inventory_usable(dialog):
    dialog.rescan()
    dialog.future.set_exception(ValueError('Model checksum mismatch.'))
    dialog.pending.pop(0)()
    assert dialog.catalog is None and not dialog.ok.enabled
    assert dialog.available.items == [] and 'checksum mismatch' in dialog.status.value
    dialog.accept()
    dialog.EndModal.assert_not_called()


def test_missing_engine_reports_native_text_only_without_claiming_ocr(dialog):
    dialog.rescan()
    dialog.future.set_result(LanguageCatalog(()))
    dialog.pending.pop(0)()
    assert 'No local OCR engine' in dialog.status.value and 'scanned pages will remain for review' in dialog.status.value
    dialog.accept()
    assert dialog.result == dialog.initial


def test_invalid_preset_file_is_preserved_but_does_not_disable_manual_model_selection(dialog):
    path = dialog.preset_root / FILENAME
    path.write_bytes(b'not valid presets')
    catalog = dialog.catalog
    dialog.rescan()
    dialog.future.set_result(catalog)
    dialog.pending.pop(0)()
    assert dialog.ok.enabled and 'Manual model selection is available' in dialog.status.value
    assert path.read_bytes() == b'not valid presets'
    dialog.accept()
    assert dialog.result == dialog.initial


@pytest.fixture
def pack_dialog(dialog, tmp_path):
    dialog.active_pack = None
    dialog.pack_profile = Control(selection=0)
    dialog.pack_codes = Control('eng ukr slk')
    dialog.pack_budget = Control('256')
    dialog.pack_source = Control(str(tmp_path / 'models'))
    dialog.pack_prepared = Control(str(tmp_path / 'prepared'))
    dialog.pack_install_source = Control(str(tmp_path / 'prepared'))
    dialog.pack_installed = Control(str(tmp_path / 'installed'))
    dialog.pack_digest = Control('a' * 64)
    dialog.pack_filter, dialog.pack_models = Control(), Control()
    dialog.pack_stop = Control()
    dialog.pack_controls = [dialog.pack_source, dialog.pack_prepared, dialog.pack_digest,
                            dialog.pack_installed, dialog.pack_codes, dialog.pack_budget]
    return dialog


def test_pack_preparation_uses_explicit_snapshot_without_activating_models(pack_dialog, monkeypatch):
    view = pack_dialog
    prepare = Mock(return_value=SimpleNamespace(path=view.pack_prepared.value, models=('eng', 'slk', 'ukr'),
                                                profile='fast', manifest_sha256='b' * 64))
    monkeypatch.setattr('carr_library.extract.ocr_model_catalog.prepare_offline_pack', prepare)
    source = view.pack_source.value
    view.prepare_pack()
    assert view.busy and not view.ok.enabled and all(not control.enabled for control in view.pack_controls)
    work = view.executor.submit.call_args.args[0]
    view.pack_source.value = 'Changed after request snapshot'
    result = work()
    assert prepare.call_args.args == (source, view.pack_prepared.value, ['eng', 'ukr', 'slk'])
    assert prepare.call_args.kwargs['max_bytes'] == 256 * 1024**2
    view.future.set_result(result)
    assert view.pack_digest.value == 'a' * 64
    view.pending.pop(0)()
    assert not view.busy and view.pack_digest.value == 'b' * 64
    assert view.active_pack is None and 'Keep this manifest SHA256 separately' in view.status.value


@pytest.mark.parametrize('value', ['0', '-1', '4097', 'all', '1.5'])
def test_invalid_pack_budget_does_not_start_preparation(pack_dialog, value):
    pack_dialog.pack_budget.value = value
    pack_dialog.prepare_pack()
    pack_dialog.executor.submit.assert_not_called()
    assert '1 to 4096' in pack_dialog.status.value


def test_installation_requires_separate_use_and_retains_manifest_identity(pack_dialog, monkeypatch):
    view = pack_dialog
    install = Mock(return_value=dict(path=view.pack_installed.value, manifest_sha256='a' * 64, models=3))
    monkeypatch.setattr('carr_library.extract.language_manager.install_offline_pack', install)
    view.install_pack()
    result = view.executor.submit.call_args.args[0]()
    assert install.call_args.kwargs['expected_manifest_sha256'] == 'a' * 64
    view.future.set_result(result)
    view.pending.pop(0)()
    assert view.active_pack is None and 'Choose Use verified pack' in view.status.value


def test_pack_activation_binds_only_verified_inventory_and_preserves_language_intent(pack_dialog, monkeypatch):
    view = pack_dialog
    catalogue = LanguageCatalog(('ukr', 'slk'), 'tesseract 5.5.0', 'verified_model_pack', 'a' * 64)
    discover = Mock(return_value=catalogue)
    monkeypatch.setattr('carr_library.ui.ocr_language_dialog.discover_languages', discover)
    view.use_pack()
    result = view.executor.submit.call_args.args[0]()
    assert discover.call_args.kwargs['model_pack_path'] == view.pack_installed.value
    view.future.set_result(result)
    view.pending.pop(0)()
    assert view.active_pack == (view.pack_installed.value, 'a' * 64)
    assert view.selected_codes == ['eng']  # No silent fallback to another language.
    view.accept()
    assert 'not installed: eng' in view.status.value
    view.selected_codes = ['ukr']
    view.accept()
    assert view.result.model_pack_sha256 == 'a' * 64
    assert view.result.model_pack_path == view.pack_installed.value
    assert view.result.languages == 'ukr'


def test_late_cancelled_pack_verification_does_not_activate(pack_dialog):
    view = pack_dialog
    view.use_pack()
    view.future.set_result(LanguageCatalog(('eng',), integrity='verified_model_pack'))
    view.stop_pack()
    view.pending.pop(0)()
    assert view.active_pack is None and 'selection is unchanged' in view.status.value


def test_pack_verification_failure_preserves_previous_selection(pack_dialog):
    view = pack_dialog
    previous = view.catalog
    view.use_pack()
    view.future.set_exception(ValueError('Checksum mismatch'))
    view.pending.pop(0)()
    assert view.catalog is previous and view.active_pack is None
    assert view.ok.enabled and 'Checksum mismatch' in view.status.value


def test_successful_pack_check_recovers_acceptance_after_initial_discovery_failure(pack_dialog):
    view = pack_dialog
    view.catalog = None
    view.ok.Disable()
    view.use_pack()
    view.future.set_result(LanguageCatalog(('eng',), integrity='verified_model_pack'))
    view.pending.pop(0)()
    assert view.ok.enabled and view.current_config().model_pack_path == view.pack_installed.value


def test_builtin_language_preset_keeps_selected_pack_binding(pack_dialog):
    view = pack_dialog
    view.active_pack = (view.pack_installed.value, 'a' * 64)
    view.catalog = LanguageCatalog(('eng', 'ukr', 'slk'), integrity='verified_model_pack')
    view._presets()
    view.presets.selection = next(i for i, row in enumerate(view.preset_items) if row[0] == 'Ukrainian')
    view.apply_preset()
    view.executor.submit.assert_not_called()
    assert view.current_config().model_pack_path == view.pack_installed.value
    assert view.current_config().languages == 'ukr'


def test_saved_pack_preset_revalidates_before_replacing_current_selection(pack_dialog):
    view = pack_dialog
    config = Config(languages='ukr', model_pack_path=view.pack_installed.value, model_pack_sha256='a' * 64)
    store_preset(view.preset_root, 'Reviewed model pack', config)
    view._presets()
    view.presets.selection = next(i for i, row in enumerate(view.preset_items) if row[2] == 'Reviewed model pack')
    view.apply_preset()
    assert view.busy and view.active_pack is None
    view.future.set_result(LanguageCatalog(('ukr',), integrity='verified_model_pack'))
    view.pending.pop(0)()
    assert view.selected_codes == ['ukr']
    assert view.current_config().model_pack_sha256 == 'a' * 64


@pytest.mark.parametrize('profile,index', [('fast', 1), ('best', 2)])
def test_profile_switch_discards_old_inventory_before_accepting_new_settings(dialog, profile, index):
    dialog.model_source = Control(selection=index)
    dialog.active_pack = ('/previous-pack', 'a' * 64)
    dialog.change_model_profile()
    assert dialog.busy and dialog.catalog is None and dialog.active_pack is None
    assert not dialog.model_source.enabled
    assert dialog.executor.submit.call_args.kwargs['model_profile'] == profile
    dialog.accept()
    assert dialog.result is None
    dialog.future.set_result(LanguageCatalog(('eng',), 'tesseract 5.5.0', 'verified_managed_profile',
                                            model_profile=profile))
    dialog.pending.pop(0)()
    assert dialog.model_source.enabled
    assert 'model profile and license checks passed' in dialog.status.value
    dialog.accept()
    assert dialog.result == Config(languages='eng', dpi=200, timeout=45, model_profile=profile)


def test_old_profile_result_cannot_enable_a_new_profile_selection(dialog):
    old = dialog.catalog
    dialog.model_source = Control(selection=1)
    dialog.change_model_profile()
    dialog.future.set_result(old)
    dialog.pending.pop(0)()
    assert dialog.catalog is None and not dialog.ok.enabled
    assert 'different profile' in dialog.status.value
    dialog.accept()
    assert dialog.result is None


@pytest.mark.parametrize('cancelled', [False, True])
def test_saved_managed_preset_requires_fresh_profile_inventory_before_activation(dialog, cancelled):
    store_preset(dialog.preset_root, 'Best Ukrainian first', Config(languages='ukr+eng', model_profile='best'))
    dialog._presets()
    dialog.presets.selection = next(i for i, row in enumerate(dialog.preset_items) if row[2] == 'Best Ukrainian first')
    previous = dialog.catalog
    dialog.apply_preset()
    assert dialog.busy and dialog.selected_codes == ['eng']
    dialog.future.set_result(LanguageCatalog(('ukr', 'eng'), integrity='verified_managed_profile', model_profile='best'))
    if cancelled:
        dialog.cancel_event.set()
    dialog.pending.pop(0)()
    if cancelled:
        assert dialog.catalog is previous and dialog.selected_codes == ['eng']
        assert dialog.current_config().model_profile == 'installed'
    else:
        assert dialog.current_config() == Config(languages='ukr+eng', dpi=200, timeout=45, model_profile='best')


def test_manager_entrypoint_uses_the_shared_official_model_manager(dialog, monkeypatch):
    manager = Mock()
    monkeypatch.setattr('carr_library.ui.ocr_model_manager.show_ocr_model_manager', manager)
    dialog.manage_models()
    manager.assert_called_once_with(dialog)
    assert dialog.busy and dialog.executor.submit.call_count == 1


def test_explicit_automatic_choice_retains_model_order_and_all_limits(dialog):
    before = dialog.initial
    dialog.selected_codes = ['ukr', 'eng']
    dialog.automatic.SetValue(True)
    dialog.accept()
    assert dialog.result == replace(before, languages='ukr+eng', automatic_languages=True)
    assert before.automatic_languages is False
    assert not (dialog.preset_root / FILENAME).exists()
    dialog.EndModal.assert_called_once_with(1)


def test_legacy_preset_is_an_explicit_manual_override(dialog):
    store_preset(dialog.preset_root, 'Manual Ukrainian', Config(languages='ukr'))
    dialog._presets()
    dialog.automatic.SetValue(True)
    dialog.presets.selection = next(i for i, row in enumerate(dialog.preset_items)
                                   if row[2] == 'Manual Ukrainian')
    dialog.apply_preset()
    assert dialog.automatic.GetValue() is False
    assert dialog.current_config() == replace(dialog.initial, languages='ukr')


@pytest.mark.parametrize('cancelled', [False, True])
def test_automatic_managed_preset_waits_for_fresh_inventory_and_preserves_cancel(dialog, cancelled):
    store_preset(dialog.preset_root, 'Automatic Best',
                 Config(languages='ukr+eng', model_profile='best', automatic_languages=True))
    dialog._presets()
    dialog.presets.selection = next(i for i, row in enumerate(dialog.preset_items)
                                   if row[2] == 'Automatic Best')
    original = dialog.catalog
    dialog.apply_preset()
    assert dialog.busy and not dialog.automatic.enabled
    assert dialog.automatic.GetValue() is False
    dialog.future.set_result(LanguageCatalog(('ukr', 'eng'), integrity='verified_managed_profile',
                                            model_profile='best'))
    if cancelled:
        dialog.cancel_event.set()
    dialog.pending.pop(0)()
    assert dialog.automatic.enabled
    if cancelled:
        assert dialog.catalog is original and dialog.automatic.GetValue() is False
        assert dialog.current_config() == dialog.initial
    else:
        assert dialog.automatic.GetValue() is True
        assert dialog.current_config() == replace(dialog.initial, languages='ukr+eng',
                                                  model_profile='best', automatic_languages=True)


def test_automatic_choice_cannot_accept_a_missing_selected_model(dialog):
    dialog.selected_codes = ['eng', 'deu']
    dialog.automatic.SetValue(True)
    dialog.accept()
    assert dialog.result is None
    assert 'not installed' in dialog.status.GetValue()
    dialog.EndModal.assert_not_called()

def _nested_ocr_prompt(monkeypatch, kind, value, hook):
    """Simulate a native modal pumping a parent event before returning OK."""
    wx = sys.modules['wx']
    def show():
        hook()
        return wx.ID_OK
    child = SimpleNamespace(ShowModal=Mock(side_effect=show), GetValue=lambda: value,
                            GetPath=lambda: value, Destroy=Mock())
    factory = Mock(return_value=child)
    monkeypatch.setattr(wx, kind, factory, raising=False)
    return child, factory


@pytest.mark.parametrize('state', ['closed', 'busy'])
def test_ocr_preset_late_name_cannot_write_after_parent_changes(dialog, monkeypatch, state):
    from carr_library.extract.ocr_languages import load_presets
    child, _ = _nested_ocr_prompt(monkeypatch, 'TextEntryDialog', 'Ґанок',
                                  lambda: setattr(dialog, state, True))
    dialog.save_preset()
    child.Destroy.assert_called_once()
    assert load_presets(dialog.preset_root) == ()
    assert not (dialog.preset_root / FILENAME).exists()
    # Retry a fresh interaction with the same retained library.
    setattr(dialog, state, False)
    child, _ = _nested_ocr_prompt(monkeypatch, 'TextEntryDialog', 'Ґанок', lambda: None)
    dialog.selected_codes = ['ukr', 'eng']
    dialog.save_preset()
    child.Destroy.assert_called_once()
    saved, = load_presets(dialog.preset_root)
    assert saved['name'] == 'Ґанок' and saved['languages'] == 'ukr+eng'


def test_ocr_preset_prompt_excludes_nested_accept_and_save(dialog, monkeypatch):
    from carr_library.extract.ocr_languages import load_presets
    entries = []
    def reenter():
        entries.append(True)
        if len(entries) == 1:
            dialog.accept()
            dialog.save_preset()
    child, factory = _nested_ocr_prompt(monkeypatch, 'TextEntryDialog', 'Ґанок', reenter)
    dialog.save_preset()
    assert entries == [True]
    factory.assert_called_once()
    child.Destroy.assert_called_once()
    assert dialog.result is None
    dialog.EndModal.assert_not_called()
    saved, = load_presets(dialog.preset_root)
    assert saved['languages'] == 'eng'
    dialog.accept()
    assert dialog.result.languages == 'eng'
    dialog.EndModal.assert_called_once()


@pytest.mark.parametrize('action', ['replace', 'delete'])
def test_ocr_preset_late_confirmation_keeps_existing_bytes(dialog, monkeypatch, action):
    from carr_library.extract.ocr_languages import load_presets
    wx = sys.modules['wx']
    for key in ('YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'YES'):
        monkeypatch.setattr(wx, key, 2, raising=False)
    store_preset(dialog.preset_root, 'Ґанок', Config(languages='ukr'))
    original = (dialog.preset_root / FILENAME).read_bytes()
    dialog._presets()
    dialog.presets.SetSelection(next(i for i, row in enumerate(dialog.preset_items) if row[2] == 'Ґанок'))
    def confirm(*args):
        dialog.closed = True
        return wx.YES
    monkeypatch.setattr(wx, 'MessageBox', Mock(side_effect=confirm), raising=False)
    if action == 'replace':
        child, _ = _nested_ocr_prompt(monkeypatch, 'TextEntryDialog', 'Ґанок', lambda: None)
        dialog.save_preset()
        child.Destroy.assert_called_once()
    else:
        dialog.remove_preset()
    wx.MessageBox.assert_called_once()
    assert (dialog.preset_root / FILENAME).read_bytes() == original
    saved, = load_presets(dialog.preset_root)
    assert saved['languages'] == 'ukr'


@pytest.mark.parametrize('stage', ['folder', 'name'])
def test_ocr_pack_picker_does_not_touch_closed_parent(dialog, monkeypatch, tmp_path, stage):
    wx = sys.modules['wx']
    for key in ('DD_DEFAULT_STYLE', 'DD_DIR_MUST_EXIST'):
        monkeypatch.setattr(wx, key, 2, raising=False)
    dialog.pack_installed = Control('original selection')
    def close():
        dialog.closed = True
    folder, _ = _nested_ocr_prompt(monkeypatch, 'DirDialog', str(tmp_path),
                                   close if stage == 'folder' else lambda: None)
    name, factory = _nested_ocr_prompt(monkeypatch, 'TextEntryDialog', 'new-pack', close)
    dialog.choose_pack_directory('pack_installed', new=True)
    folder.Destroy.assert_called_once()
    if stage == 'folder':
        factory.assert_not_called()
    else:
        name.Destroy.assert_called_once()
    assert dialog.pack_installed.GetValue() == 'original selection'
    assert not dialog.pack_installed.focused


def test_ocr_manager_nested_reentry_and_closed_rescan_refused(dialog, monkeypatch):
    from carr_library.ui import ocr_model_manager
    opened = []
    def manager(parent):
        opened.append(parent)
        if len(opened) == 1:
            parent.manage_models()
            parent.accept()
        parent.closed = True
    monkeypatch.setattr(ocr_model_manager, 'show_ocr_model_manager', manager)
    dialog.rescan = Mock()
    dialog.manage_models()
    assert opened == [dialog]
    assert dialog.result is None
    dialog.EndModal.assert_not_called()
    dialog.rescan.assert_not_called()


@pytest.mark.parametrize('stage', ['executor', 'controls'])
def test_ocr_constructor_failure_destroys_owned_window_and_executor(dialog, monkeypatch, stage):
    import concurrent.futures
    from carr_library.ui.ocr_language_dialog import create_ocr_dialog
    wx = sys.modules['wx']
    destroyed, created = [], []
    primary = RuntimeError('initialization failure')
    class NativeDialog:
        def __init__(self, *args, **kwargs):
            created.append(self)
        def Destroy(self):
            destroyed.append(self)
            return True
    executor = SimpleNamespace(shutdown=Mock())
    def fail(*args, **kwargs):
        raise primary
    monkeypatch.setattr(wx, 'Dialog', NativeDialog, raising=False)
    for key in ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL'):
        monkeypatch.setattr(wx, key, 2, raising=False)
    monkeypatch.setattr(wx, 'BoxSizer', fail, raising=False)
    monkeypatch.setattr(concurrent.futures, 'ThreadPoolExecutor',
                        fail if stage == 'executor' else lambda **kwargs: executor)
    with pytest.raises(RuntimeError) as caught:
        create_ocr_dialog(None)
    assert caught.value is primary
    assert destroyed == created and len(destroyed) == 1
    assert destroyed[0].closed and destroyed[0].cancel_event.is_set()
    if stage == 'controls':
        executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
    else:
        executor.shutdown.assert_not_called()
    assert destroyed[0].Destroy() is False
    assert len(destroyed) == 1
