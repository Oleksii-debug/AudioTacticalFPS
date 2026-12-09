"""Component tests: actual dialog/controller code, controlled native peers."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
import re
import sys

import pytest

from carr_library.reader.appearance import ReaderAppearancePreferences, ReaderFont, AppearanceSnapshot
from carr_library.ui import reader_appearance as ui, export_destination as export
from tests.spelling._fixtures import Widget as BaseWidget, Sizer


class Widget(BaseWidget):
    def __init__(self, parent=None, *args, **kwargs):
        if len(args) > 1:
            kwargs['label'] = args[1]
        super().__init__(parent, *args, **kwargs)
        self.title = kwargs.get('title', '')
        if 'initial' in kwargs:
            self.value = kwargs['initial']
        self.control_id = args[0] if args else None

    def GetParent(self):
        self.native()
        return self.parent

    def SetEscapeId(self, value):
        self.native()
        self.escape = value


@pytest.fixture
def dialog_factory(monkeypatch):
    constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VSCROLL', 'VERTICAL', 'HORIZONTAL',
                 'ALL', 'EXPAND', 'TE_READONLY', 'TE_MULTILINE', 'EVT_BUTTON', 'EVT_CLOSE',
                 'EVT_TEXT', 'EVT_SPINCTRL', 'EVT_WINDOW_DESTROY', 'ID_CANCEL', 'ID_ANY')
    wx = SimpleNamespace(**{name: 10 + i for i, name in enumerate(constants)})
    for name in ('Dialog', 'ScrolledWindow', 'TextCtrl', 'StaticText', 'SpinCtrl', 'Button'):
        setattr(wx, name, Widget)
    wx.BoxSizer = Sizer
    styles = Mock(return_value='')
    monkeypatch.setattr(ui, 'apply_appearance', styles)
    dialogs = []

    def create(language, *, preferences=None, contrast=False):
        frame = Widget()
        frame.ui_language = language
        owner = Widget(frame)
        prefs = preferences or ReaderAppearancePreferences()
        snapshot = AppearanceSnapshot(prefs, 'synthetic-revision')
        binding = SimpleNamespace(window=owner, wx=wx, closed=False, alive=lambda: True,
            check=Mock(), contrast=lambda: contrast,
            save=Mock(side_effect=lambda prefs, **kwargs: (AppearanceSnapshot(prefs, 'next-revision'), '')))
        dialog = ui.create_appearance_dialog(binding, snapshot)
        dialogs.append(dialog)
        return dialog, binding, frame

    yield create
    for dialog in dialogs:
        if dialog:
            dialog.Destroy()


@pytest.mark.parametrize('lang,title,font,status', [
    ('en', 'Reader appearance', 'Selected font', 'Appearance status'),
    ('uk', 'Вигляд читалки', 'Вибраний шрифт', 'Стан налаштування вигляду'),
])
def test_appearance_names_and_focus(dialog_factory, lang, title, font, status):
    dialog, binding, frame = dialog_factory(lang)
    assert dialog.title == title
    assert dialog.GetName() == title
    assert dialog.font_summary.GetName() == font
    assert dialog.status.GetName() == status
    assert dialog.zoom.focused
    assert dialog.escape == binding.wx.ID_CANCEL
    assert dialog.buttons['close'].control_id == binding.wx.ID_CANCEL
    assert frame.ui_language == lang
    assert 'Український текст — English text — 0123456789' in dialog.preview.value


@pytest.mark.parametrize('lang', ['en', 'uk'])
def test_appearance_mnemonics_are_unique_and_not_spoken(dialog_factory, lang):
    dialog, _, _ = dialog_factory(lang)
    labels = [button.label for button in dialog.buttons.values()]
    labels += [child.label for child in dialog.children[0].children
               if '&' in child.label and child not in dialog.buttons.values()]
    keys = [m.group(1).upper() for label in labels for m in re.finditer(r'&([A-Za-z])', label)]
    assert sorted(keys) == sorted('ZYFTBCSR')
    for button in dialog.buttons.values():
        assert '&' not in button.GetName()
        assert not re.search(r' \([A-Z]\)$', button.GetName())
    assert '&' not in dialog.zoom.GetName()
    if lang == 'uk':
        assert dialog.buttons['save'].GetName() == 'Зберегти вигляд'
        assert dialog.buttons['reset'].GetName() == 'Скинути до системних параметрів'


@pytest.mark.parametrize('lang,summary,reset,saved', [
    ('en', 'Local {font} — Шрифт, 13.5 points, italic, weight 700', 'System defaults previewed.', 'Reader appearance saved.'),
    ('uk', 'Local {font} — Шрифт, 13.5 пт, курсив, насиченість 700', 'Показано системні параметри.', 'Вигляд читалки збережено.'),
])
def test_appearance_status_and_summaries_preserve_raw_values(dialog_factory, lang, summary, reset, saved):
    prefs = ReaderAppearancePreferences(ReaderFont('Local {font} — Шрифт', 13.5, 700, 'italic'),
                                       '#ABCDEF', '#123456', 175)
    dialog, binding, frame = dialog_factory(lang, preferences=prefs)
    assert dialog.font_summary.value == summary
    assert '#ABCDEF' in dialog.colour_summary.value and '#123456' in dialog.colour_summary.value
    assert dialog.candidate == prefs
    dialog.on_save()
    binding.save.assert_called_once_with(prefs, expected_token='synthetic-revision')
    assert dialog.expected_token == 'next-revision'
    assert saved in dialog.status.value
    dialog.on_reset()
    assert reset in dialog.status.value
    assert dialog.candidate == ReaderAppearancePreferences()
    assert frame.ui_language == lang


@pytest.mark.parametrize('lang', ['en', 'uk'])
def test_appearance_save_errors_keep_raw_diagnostics(dialog_factory, lang):
    dialog, binding, _ = dialog_factory(lang)
    diagnostic = 'Raw failure {original} — Україна'
    binding.save.side_effect = OSError(diagnostic)
    dialog.on_save()
    assert diagnostic in dialog.status.value
    prefix = 'Не вдалося завершити збереження вигляду:' if lang == 'uk' else 'Appearance save needs attention:'
    assert dialog.status.value.startswith(prefix)
    assert dialog.expected_token == 'synthetic-revision'


@pytest.mark.parametrize('lang', ['en', 'uk'])
@pytest.mark.parametrize('contrast', [True, None, False])
def test_preview_respects_contrast_without_overwriting_candidate(dialog_factory, lang, contrast):
    prefs = ReaderAppearancePreferences(foreground='#102030', background='#405060')
    dialog, binding, _ = dialog_factory(lang, preferences=prefs, contrast=contrast)
    assert dialog.buttons['foreground'].enabled is (contrast is False)
    assert dialog.buttons['background'].enabled is (contrast is False)
    assert dialog.candidate == prefs
    binding.save.assert_not_called()


@pytest.mark.parametrize('first', [True, None, False])
def test_multi_control_style_uses_one_contrast_snapshot(monkeypatch, first):
    binding = object.__new__(ui.ReaderAppearance)
    binding.check = Mock()
    binding._styled = False
    binding._applying = False
    binding.controls = (object(), object(), object())
    binding.window, binding.wx = SimpleNamespace(ui_language='uk'), object()
    binding.snapshot = AppearanceSnapshot(ReaderAppearancePreferences(zoom_percent=150), None)
    binding.contrast = Mock(side_effect=[first, not first, not first])
    apply = Mock(return_value='notice')
    monkeypatch.setattr(ui, 'apply_appearance', apply)
    assert binding._apply() == 'notice'
    assert binding.contrast.call_count == 1
    assert [call.kwargs['high_contrast'] for call in apply.call_args_list] == [first] * 3
    assert binding._styled and not binding._applying


@pytest.mark.parametrize('lang', ['en', 'uk'])
@pytest.mark.parametrize('answer,approved', [(10, True), (11, False), (12, False)])
def test_export_confirmation_preserves_identity_and_defaults_to_no(monkeypatch, tmp_path, lang, answer, approved):
    target = tmp_path / 'Цитата {2026}.txt'
    target.write_bytes(b'old')
    frame = SimpleNamespace(ui_language=lang)
    parent = SimpleNamespace(GetParent=lambda: frame)
    snapshot = SimpleNamespace(require_absent=False, target=target)
    capture = Mock(return_value=snapshot)
    monkeypatch.setattr(export, 'capture_export_destination', capture)
    question = Mock()
    question.ShowModal.return_value = answer
    wx = SimpleNamespace(YES_NO=1, NO_DEFAULT=2, ICON_QUESTION=4, ID_YES=10,
                         MessageDialog=Mock(return_value=question))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    result = export.approve_export_destination(parent, target, private_root=tmp_path / 'library')
    args, kwargs = wx.MessageDialog.call_args
    assert args[0] is parent
    assert str(target) in args[1]
    assert kwargs['style'] == 7
    assert result is (snapshot if approved else None)
    if lang == 'uk':
        assert args[2] == 'Заміна файла експорту'
        assert args[1].startswith('Замінити наявний файл експорту?')
        question.SetYesNoLabels.assert_called_once_with('Замінити', 'Залишити наявний файл')
    else:
        assert args[2] == 'Replace export file'
        question.SetYesNoLabels.assert_not_called()
    question.Destroy.assert_called_once()
    capture.assert_called_once_with(target, private_root=tmp_path / 'library')
    assert target.read_bytes() == b'old'


def test_export_question_failure_still_destroys_native_peer(monkeypatch, tmp_path):
    frame = SimpleNamespace(ui_language='uk')
    question = Mock()
    question.SetYesNoLabels.side_effect = RuntimeError('Synthetic native-label failure')
    wx = SimpleNamespace(YES_NO=1, NO_DEFAULT=2, ICON_QUESTION=4, ID_YES=10,
                         MessageDialog=Mock(return_value=question))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    with pytest.raises(RuntimeError, match='Synthetic native-label failure'):
        export._confirm_replace(frame, tmp_path / 'existing.txt')
    question.Destroy.assert_called_once()
    question.ShowModal.assert_not_called()


@pytest.mark.parametrize('lang', ['en', 'uk'])
@pytest.mark.parametrize('contrast', [True, None, False])
def test_actual_style_preserves_source_and_reports_missing_font(monkeypatch, lang, contrast):
    prefs = ReaderAppearancePreferences(ReaderFont('Missing {face} — Шрифт', 20),
                                       '#ABCDEF', '#123456', 125)
    binding = object.__new__(ui.ReaderAppearance)
    binding.check = Mock()
    binding._styled = binding._applying = False
    control = Mock()
    control.value, control.selection = 'Source 😀\nReading copy', (3, 10)
    control.GetDefaultAttributes.return_value = SimpleNamespace(font=object())
    font = Mock()
    font.GetFractionalPointSize.return_value = 10.0
    wx = SimpleNamespace(Font=Mock(return_value=font),
        FontEnumerator=SimpleNamespace(IsValidFacename=lambda face: False),
        SystemSettings=SimpleNamespace(GetColour=lambda value: value),
        SYS_COLOUR_WINDOWTEXT='OS text', SYS_COLOUR_WINDOW='OS background',
        Colour=lambda value: value, NullColour=object(), NullFont=object())
    binding.controls = (control,)
    binding.window, binding.wx = SimpleNamespace(ui_language=lang), wx
    binding.snapshot = AppearanceSnapshot(prefs, None)
    binding.contrast = lambda: contrast
    notice = binding._apply()
    assert 'Missing {face} — Шрифт' in notice
    assert ('недоступний' if lang == 'uk' else 'unavailable') in notice
    if contrast is not False:
        control.SetForegroundColour.assert_called_once_with('OS text')
        control.SetBackgroundColour.assert_called_once_with('OS background')
        assert ('системні кольори' if lang == 'uk' else 'system text colours') in notice
    else:
        control.SetForegroundColour.assert_called_once_with('#ABCDEF')
        control.SetBackgroundColour.assert_called_once_with('#123456')
    font.SetFractionalPointSize.assert_called_once_with(12.5)
    control.SetFont.assert_called_once_with(font)
    assert (control.value, control.selection) == ('Source 😀\nReading copy', (3, 10))
    assert binding.snapshot.preferences == prefs


@pytest.mark.parametrize('lang', ['en', 'uk'])
def test_saved_warning_does_not_query_destroyed_owner_again(monkeypatch, lang):
    binding = object.__new__(ui.ReaderAppearance)
    binding.check = Mock()
    binding.root = 'synthetic root'
    frame = SimpleNamespace(ui_language=lang)
    binding.window = SimpleNamespace(GetParent=Mock(return_value=frame))
    prefs = ReaderAppearancePreferences(zoom_percent=175)
    receipt = AppearanceSnapshot(prefs, 'committed')
    def save(*args, **kwargs):
        binding.window.GetParent.side_effect = RuntimeError('destroyed native parent')
        return receipt
    monkeypatch.setattr(ui, 'save_appearance', save)
    binding._apply = Mock(side_effect=RuntimeError('apply failed after publication'))
    result, notice = binding.save(prefs, expected_token='previous')
    assert result is receipt and binding.snapshot is receipt
    assert 'apply failed after publication' in notice
    assert notice.startswith('Вигляд збережено' if lang == 'uk' else 'Appearance was saved')
