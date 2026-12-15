"""Dynamic evidence-view contracts; fake wx, no Windows or NVDA verdict."""
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.audio.engines import Voice
from carr_library.language_qualification import parse_run_evidence
from carr_library.ui import language_matrix as ui


def _wx(monkeypatch, platform):
    focus = SimpleNamespace(control=None)

    class Widget:
        def __init__(self, parent=None, *args, **kwargs):
            self.parent = parent
            self.value = kwargs.get('value', '')
            self.style = kwargs.get('style', 0)
            self.choices = list(kwargs.get('choices', ()))
            self.selection = -1
            self.name = ''
            self.insertion = None
            self.enabled = True

        def SetName(self, value): self.name = value
        def Set(self, values): self.choices = list(values)
        def SetSelection(self, value): self.selection = value
        def GetSelection(self): return self.selection
        def ChangeValue(self, value): self.value = value
        def GetValue(self): return self.value
        def SetInsertionPoint(self, value): self.insertion = value
        def SetFocus(self): focus.control = self
        def GetParent(self): return self.parent
        def Enable(self): self.enabled = True
        def Disable(self): self.enabled = False
        def Bind(self, *args): pass
        def Add(self, *args): pass
        def AddPage(self, *args): pass
        def SetSizer(self, *args): pass
        def SetMinSize(self, *args): pass
        def SetEscapeId(self, value): self.escape_id = value

    wx = SimpleNamespace(Platform=platform, focus=focus, ID_CANCEL=5101)
    for name in ('Dialog', 'Panel', 'Notebook', 'TextCtrl', 'StaticText', 'Choice',
                 'ListBox', 'Button', 'BoxSizer'):
        setattr(wx, name, Widget)
    for index, name in enumerate(('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL',
            'HORIZONTAL', 'LEFT', 'RIGHT', 'TOP', 'BOTTOM', 'ALL', 'EXPAND',
            'ALIGN_RIGHT', 'ALIGN_CENTER_VERTICAL', 'TE_READONLY', 'TE_MULTILINE',
            'TE_PROCESS_ENTER', 'TE_RICH2')):
        setattr(wx, name, 1 << index)
    for name in ('EVT_BUTTON', 'EVT_CLOSE', 'EVT_TEXT', 'EVT_TEXT_ENTER',
                 'EVT_CHOICE', 'EVT_LISTBOX'):
        setattr(wx, name, object())
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx


def _long_observations(controller, language_id):
    return parse_run_evidence({
        'schema': 'carr.language-run-evidence/1',
        'catalog_sha256': controller.catalog.source.sha256,
        'observations': [dict(language_id=language_id, capability='asr', locale='uk-UA',
            engine='Synthetic metadata engine', runtime_identity='Preserved {identity}',
            source_commit='a' * 40, proof_sha256=str(index) * 64,
            result='failed' if index == 1 else 'passed',
            detail=('Доказ 𝄞 {literal} ' * 90) + f' exact tail {index}')
            for index in (1, 2, 3)],
    }, controller.catalog)


@pytest.mark.parametrize('platform', ['__WXMSW__', '__WXGTK__'])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_dynamic_long_evidence_and_inventory_keep_complete_text_and_focus(monkeypatch, platform, language):
    wx = _wx(monkeypatch, platform)
    controller = ui.LanguageMatrixController()
    frame = SimpleNamespace(ui_language=language, library=object(), cancel_event=Event(),
        working=False, busy=False, _closing=False)
    frame.run_job = lambda title, operation, done, failed: done(operation())
    dialog = ui._native_dialog_type()(frame, controller)
    details, inventory = dialog.details, dialog.inventory
    for field in (details, inventory):
        assert field.style & wx.TE_READONLY
        assert field.style & wx.TE_MULTILINE
        assert bool(field.style & wx.TE_RICH2) == (platform == '__WXMSW__')
    # This field starts short, then receives full raw execution evidence.
    dialog.search.ChangeValue('Українська')
    dialog.filter()
    selected, = dialog.rows
    original = details.GetValue()
    assert len(original) < 4096
    reports = _long_observations(controller, selected.language.id)
    controller.set_evidence(reports)
    dialog.filter()
    expected = controller.details(dialog.rows[0], dialog.tr)
    assert len(expected) > 4096
    assert dialog.details is details and details.GetValue() == expected
    assert details.insertion == 0 and wx.focus.control is dialog.search
    assert all(report.detail in expected and report.proof_sha256 in expected for report in reports)
    assert controller.matrix.summary()['qualified_entries'] == 0
    # The explicit refresh updates the already-created inventory control.
    voices = tuple(Voice(f'fixture:{index}', 'Довгий {голос} 𝄞 ' * 180,
        ('uk-UA',), 'Synthetic fixture', license='Unchanged metadata license')
        for index in range(3))
    observed = ui.InstalledVoiceInventory(voices, ('Unchanged {adapter notice}',), 'synthetic')
    monkeypatch.setattr(ui, 'collect_installed_voices', lambda *args, **kwargs: observed)
    dialog.refresh()
    assert dialog.inventory is inventory
    assert len(inventory.GetValue()) > 4096
    assert inventory.GetValue() == controller.inventory_text(dialog.tr)
    assert inventory.insertion == 0 and wx.focus.control is dialog.search
    assert all(voice.name in inventory.GetValue() for voice in voices)
    assert controller.evidence == reports
    controller.set_evidence(())
    dialog.filter()
    assert dialog.details is details and details.GetValue() == original
    assert details.insertion == 0 and wx.focus.control is dialog.search
    assert controller.matrix.summary()['qualified_entries'] == 0
    assert dialog.escape_id == wx.ID_CANCEL
