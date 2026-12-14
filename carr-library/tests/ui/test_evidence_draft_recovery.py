"""Real database and draft files behind explicit headless native-control doubles."""
import ast
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.citations.anchors import format_citation
from carr_library.evidence_drafts import EvidenceDrafts


class Control:
    def __init__(self, value=''):
        self.value, self.items, self.selection = value, [], 0
        self.focused = False
    def GetValue(self):
        return self.value
    def SetValue(self, value):
        self.value = value
    ChangeValue = SetValue
    def GetSelection(self):
        return self.selection
    def SetSelection(self, value):
        self.selection = value
    def Clear(self):
        self.items.clear()
        self.selection = -1
    def Append(self, value):
        self.items.append(value)
    def Enable(self, value=True):
        pass
    def SetFocus(self):
        self.focused = True


@pytest.fixture
def recovery(tmp_path):
    queued = []
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetSelection.return_value = 0
    wx = SimpleNamespace(Panel=object, YES=1, ID_OK=1, ID_CANCEL=0, YES_NO=2, NO_DEFAULT=4, ICON_QUESTION=8,
                         MessageBox=Mock(return_value=1), SingleChoiceDialog=Mock(return_value=chooser),
                         CallAfter=queued.append)
    env = dict(wx=wx, replace=replace, format_citation=format_citation)
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui'
    for name in ('evidence_panel.py', 'desktop_evidence_panel.py'):
        tree = ast.parse((source / name).read_text(encoding='utf-8'))
        nodes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source / name), 'exec'), env)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Recovery native workflow')
    topic = app.create_topic(workspace, 'Research')
    app.add_text(workspace, 'Source', 'Exact original passage.')
    hit, = app.search(workspace, 'Exact')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Saved note')
    panel = object.__new__(env['DesktopEvidencePanel'])
    panel.workspace, panel.topic = workspace, topic
    panel.transaction = lambda: app.evidence_transaction(workspace)
    panel.rows = app.evidence(workspace, topic)
    panel.displayed = panel.rows[0]
    for name in ('items', 'page_choice', 'quote', 'citation', 'note', 'status', 'save_button'):
        setattr(panel, name, Control())
    panel.note.SetValue('Saved note')
    panel._desktop_ready, panel._evidence_epoch = True, 0
    panel.frame = SimpleNamespace(working=False, _closing=False, cancel_event=Event(),
        evidence=panel, active=(workspace, topic), run_job=Mock(), report=Mock(), library=app)
    panel._recovery_store = EvidenceDrafts(app.root)
    panel._recovery_owned = panel._recovery_pending = None
    panel._recovery_seen = set()
    panel._recovery_loading = panel._recovery_disposed = panel._recovery_discarded = False
    panel._recovery_error = ''
    panel._recovery_timer = SimpleNamespace(IsRunning=lambda: False, StartOnce=Mock(), Stop=Mock())
    panel._review_recovery_copy = Mock()
    return panel, app, chooser, wx, queued


def checkpoint(panel, text):
    panel.note.SetValue(text)
    panel._recovery_edited(SimpleNamespace(Skip=Mock()))
    panel._flush_recovery()
    return panel._recovery_owned


def execute(panel, *, before_completion=None):
    _, operation, complete, failed = panel.frame.run_job.call_args.args
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            result = pool.submit(operation).result()
        except Exception as error:
            failed(error)
            return False
    if before_completion:
        before_completion()
    complete(result)
    return True


def test_explicit_recover_restores_editor_only_after_authorization(recovery):
    panel, app, _, _, _ = recovery
    draft = panel._recovery_store.checkpoint(panel.displayed, 'Відновлена думка 🚂')
    panel.recover_draft()
    assert panel.note.GetValue() == draft.text and panel._dirty()
    assert panel.note.focused and 'recovered' in panel.status.GetValue()
    assert app.evidence(panel.workspace, panel.topic)[0].note == 'Saved note'
    assert panel._recovery_owned == draft


@pytest.mark.parametrize('choice', [1, 2])
def test_discard_and_keep_choices_do_not_replace_saved_note(recovery, choice):
    panel, app, chooser, _, _ = recovery
    draft = panel._recovery_store.checkpoint(panel.displayed, 'Recovery copy')
    chooser.GetSelection.return_value = choice
    panel.recover_draft()
    assert panel.note.GetValue() == 'Saved note'
    assert app.evidence(panel.workspace, panel.topic)[0].note == 'Saved note'
    assert panel._recovery_store.get(*draft.key) == (None if choice == 1 else draft)


def test_revocation_during_native_confirmation_never_reveals_draft(recovery):
    panel, app, chooser, _, _ = recovery
    draft = panel._recovery_store.checkpoint(panel.displayed, 'Private recovery note')
    chooser.ShowModal.side_effect = lambda: (app.archive_workspace(panel.workspace) or 1)
    panel.recover_draft()
    assert panel.note.GetValue() == 'Saved note'
    assert 'unavailable' in panel.status.GetValue()
    assert panel._recovery_store.get(*draft.key) == draft
    panel._review_recovery_copy.assert_not_called()


def test_changed_note_baseline_can_only_be_reviewed_without_replacing_editor(recovery):
    panel, app, _, _, _ = recovery
    draft = panel._recovery_store.checkpoint(panel.displayed, 'Earlier draft')
    with app.evidence_transaction(panel.workspace) as service:
        service.edit_note(panel.topic, panel.displayed.evidence_id, 'Another editor saved this')
    panel.rows = app.evidence(panel.workspace, panel.topic)
    panel.displayed = panel.rows[0]
    panel.note.SetValue(panel.displayed.note)
    panel.recover_draft()
    panel._review_recovery_copy.assert_called_once_with(draft)
    assert panel.note.GetValue() == 'Another editor saved this'
    assert panel._recovery_owned is None
    assert panel._recovery_store.get(*draft.key) == draft


def test_stale_confirmation_never_overwrites_newer_recovery_revision(recovery):
    panel, _, chooser, _, _ = recovery
    first = panel._recovery_store.checkpoint(panel.displayed, 'Earlier draft')
    saved = []
    def newer():
        saved.append(panel._recovery_store.checkpoint(panel.displayed, 'Newer draft', expected=first.revision))
        return 1
    chooser.ShowModal.side_effect = newer
    panel.recover_draft()
    assert panel.note.GetValue() == 'Saved note'
    assert panel._recovery_store.get(*first.key) == saved[0]
    assert 'Nothing was replaced' in panel.status.GetValue()


def test_successful_save_removes_only_saved_checkpoint(recovery):
    panel, app, _, _, _ = recovery
    draft = checkpoint(panel, 'Ready to commit')
    panel.save_note()
    assert execute(panel)
    assert app.evidence(panel.workspace, panel.topic)[0].note == 'Ready to commit'
    assert panel._recovery_store.get(*draft.key) is None
    assert not panel._dirty()


def test_newer_edit_during_save_is_checkpointed_against_new_saved_baseline(recovery):
    panel, app, _, _, _ = recovery
    first = checkpoint(panel, 'Saved version')
    panel.save_note()
    assert execute(panel, before_completion=lambda: checkpoint(panel, 'Newer unsaved version'))
    current = app.evidence(panel.workspace, panel.topic)[0]
    draft = panel._recovery_store.get(*first.key)
    assert current.note == 'Saved version'
    assert draft.text == panel.note.GetValue() == 'Newer unsaved version'
    assert draft.matches(current) and draft.revision != first.revision


def test_failed_note_commit_preserves_exact_recovery_revision(recovery):
    panel, app, _, _, _ = recovery
    draft = checkpoint(panel, 'Do not lose this')
    original = panel.transaction
    @contextmanager
    def rejected():
        with original() as service:
            yield service
            raise RuntimeError('Synthetic commit failure')
    panel.transaction = rejected
    panel.save_note()
    assert not execute(panel)
    assert panel._recovery_store.get(*draft.key) == draft
    assert panel.note.GetValue() == draft.text
    assert app.evidence(panel.workspace, panel.topic)[0].note == 'Saved note'


def test_panel_destruction_flushes_cached_pending_text_without_reading_controls(recovery):
    panel, _, _, _, _ = recovery
    first = checkpoint(panel, 'First edit')
    panel.note.SetValue('Last edit before destruction')
    panel._recovery_edited(SimpleNamespace(Skip=Mock()))
    assert panel._recovery_store.get(*first.key).text == 'First edit'
    panel.note.GetValue = Mock(side_effect=RuntimeError('Native control already destroyed'))
    panel._recovery_destroy(SimpleNamespace(GetEventObject=lambda: panel, Skip=Mock()))
    assert panel._recovery_store.get(*first.key).text == 'Last edit before destruction'
    assert panel._recovery_disposed


def test_explicit_discard_does_not_recreate_draft_during_destruction(recovery):
    panel, _, _, _, _ = recovery
    draft = checkpoint(panel, 'Intentionally discarded')
    assert panel.discard_recovery()
    panel._recovery_destroy(SimpleNamespace(GetEventObject=lambda: panel, Skip=Mock()))
    assert panel._recovery_store.get(*draft.key) is None


def test_corrupt_recovery_storage_reports_error_and_keeps_editor(recovery):
    panel, _, _, _, _ = recovery
    panel._recovery_store.path.write_bytes(b'broken existing file')
    checkpoint(panel, 'Text remains editable')
    assert panel.note.GetValue() == 'Text remains editable'
    assert 'could not be saved' in panel.status.GetValue()
    assert panel._recovery_store.path.read_bytes() == b'broken existing file'


def test_declined_or_failed_discard_keeps_scope_open(recovery):
    panel, _, _, wx, _ = recovery
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/workspace_shell.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    method = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == '_confirm')
    env = dict(wx=wx)
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), 'exec'), env)
    frame = SimpleNamespace(evidence=panel, _dirty=lambda: True,
                            _shell_text=lambda message: message)
    draft = checkpoint(panel, 'Keep unless explicitly discarded')
    wx.MessageBox.return_value = 0
    assert not env['_confirm'](frame)
    assert panel._recovery_store.get(*draft.key) == draft
    wx.MessageBox.return_value = 1
    panel._recovery_store.discard = Mock(side_effect=OSError('Disk unavailable'))
    assert not env['_confirm'](frame)
    assert panel.note.GetValue() == 'Keep unless explicitly discarded'


@pytest.mark.parametrize('language,choices,title,statuses', [
    ('en', ('Recover unsaved draft', 'Discard this recovery copy', 'Keep recovery copy for later'),
     'Recover research note', ('Research note draft recovered.', 'Recovery copy discarded.', 'Recovery copy kept.')),
    ('uk', ('Відновити незбережену чернетку', 'Відкинути цю копію для відновлення', 'Залишити копію для відновлення на потім'),
     'Відновити дослідницьку нотатку', ('Чернетку дослідницької нотатки відновлено.', 'Копію для відновлення відкинуто.', 'Копію для відновлення залишено.')),
])
@pytest.mark.parametrize('choice', [0, 1, 2])
def test_recovery_language_keeps_choices_and_note_identity(recovery, language, choices, title, statuses, choice):
    panel, app, chooser, wx, _ = recovery
    panel.frame.ui_language = language
    original = panel.displayed
    text = 'Не перекладати {note} & English'
    draft = panel._recovery_store.checkpoint(original, text)
    chooser.GetSelection.return_value = choice
    panel.recover_draft()
    _, _, caption, options = wx.SingleChoiceDialog.call_args.args
    assert caption == title
    assert tuple(options) == choices
    chooser.SetSelection.assert_called_once_with(2)
    assert panel.status.GetValue().startswith(statuses[choice])
    assert panel.note.GetValue() == (text if choice == 0 else original.note)
    assert app.evidence(panel.workspace, panel.topic)[0] == original
    assert panel._recovery_store.get(*draft.key) == (None if choice == 1 else draft)


@pytest.mark.parametrize('language,expected', [
    ('en', 'Review earlier recovery copy (read only)'),
    ('uk', 'Переглянути попередню копію для відновлення (лише читання)'),
])
def test_earlier_recovery_choice_is_read_only_in_both_languages(recovery, language, expected):
    panel, app, _, wx, _ = recovery
    panel.frame.ui_language = language
    draft = panel._recovery_store.checkpoint(panel.displayed, 'Original {draft}')
    with app.evidence_transaction(panel.workspace) as service:
        service.edit_note(panel.topic, panel.displayed.evidence_id, 'Інший текст {note}')
    panel.rows = app.evidence(panel.workspace, panel.topic)
    panel.displayed = panel.rows[0]
    panel.note.SetValue(panel.displayed.note)
    panel.recover_draft()
    assert wx.SingleChoiceDialog.call_args.args[3][0] == expected
    panel._review_recovery_copy.assert_called_once_with(draft)
    assert panel.note.GetValue() == 'Інший текст {note}'
    assert panel._recovery_store.get(*draft.key) == draft


@pytest.mark.parametrize('language,load_title,count,save_title,saved', [
    ('en', 'Loading saved evidence', '1 saved evidence items.', 'Saving research note', 'Note saved.'),
    ('uk', 'Завантаження збережених доказів', 'Кількість збережених доказів: 1.',
     'Збереження дослідницької нотатки', 'Нотатку збережено.'),
])
def test_evidence_refresh_and_save_feedback_follows_interface_locale(recovery, language, load_title, count, save_title, saved):
    panel, app, _, _, _ = recovery
    panel.frame.ui_language = language
    original = panel.displayed
    assert panel.refresh()
    from carr_library.ui.progress_labels import caption
    assert panel.frame.run_job.call_args.args[0] == 'Loading saved evidence'
    assert caption(language, panel.frame.run_job.call_args.args[0]) == load_title
    assert execute(panel)
    assert panel.status.GetValue() == count
    assert panel.quote.GetValue() == original.anchor.quote
    assert panel.citation.GetValue() == format_citation(original.anchor)
    panel.note.SetValue('Untranslated {note} & Нотатка')
    assert panel.save_note()
    assert panel.frame.run_job.call_args.args[0] == 'Saving research note'
    assert caption(language, panel.frame.run_job.call_args.args[0]) == save_title
    assert execute(panel)
    assert panel.status.GetValue() == saved
    assert panel.note.focused
    assert app.evidence(panel.workspace, panel.topic)[0].note == 'Untranslated {note} & Нотатка'


def test_recovery_fixed_diagnostic_is_localized_without_formatting_error_text(recovery):
    panel, _, _, _, _ = recovery
    panel.frame.ui_language = 'uk'
    panel._authorized_recovery_row = Mock(side_effect=RuntimeError('detail {raw} & unchanged'))
    panel.recover_draft()
    assert panel.status.GetValue().startswith('Відновлення недоступне;')
    assert panel.status.GetValue().endswith('detail {raw} & unchanged')
    assert panel.status.focused
    assert panel.note.GetValue() == 'Saved note'



@pytest.mark.parametrize('language,expected_name,expected_part', [
    ('en', 'Research note (editable)', 'Source part 1 of 1; '),
    ('uk', 'Дослідницька нотатка (редагування)', 'Частина джерела 1 з 1; '),
])
def test_relabel_does_not_reload_evidence_or_replace_unsaved_text(recovery, language, expected_name, expected_part):
    panel, _, _, _, _ = recovery
    panel.frame.ui_language = language
    original = panel.displayed
    panel.note.SetValue('Unsaved {note}')
    named, labelled = Mock(), Mock()
    panel._language_names = [(named, 'Research note (editable)')]
    panel._language_labels = [(labelled, 'Research note (editable)')]
    choice = Mock()
    choice.GetCount.return_value = 1
    choice.GetSelection.return_value = 0
    choice.GetString.return_value = 'Old caption'
    panel.page_choice = choice
    panel.Layout = Mock()
    panel.apply_catalog_language()
    named.SetName.assert_called_once_with(expected_name)
    labelled.SetLabel.assert_called_once_with(expected_name)
    assert choice.SetString.call_args.args == (0, expected_part + original.anchor.locator.display())
    choice.SetSelection.assert_not_called()
    panel.frame.run_job.assert_not_called()
    assert panel.note.GetValue() == 'Unsaved {note}'
    assert panel.displayed is original
    assert not panel.note.focused


@pytest.mark.parametrize('boundary', [
    'BoxSizer', 'StaticText', 'TextCtrl', 'Button', 'SetSizer',
    'SetEscapeId', 'SetFocus', 'ShowModal', None,
])
def test_earlier_recovery_dialog_construction_failure_keeps_draft_and_reopens(
        recovery, monkeypatch, boundary):
    panel, app, chooser, wx, _ = recovery
    # Exercise the actual consumer rather than the fixture's review mock.
    del panel._review_recovery_copy
    draft = panel._recovery_store.checkpoint(panel.displayed, 'Earlier draft — {literal} 🚂')
    with app.evidence_transaction(panel.workspace) as service:
        service.edit_note(panel.topic, panel.displayed.evidence_id, 'Newer saved note')
    panel.rows = app.evidence(panel.workspace, panel.topic)
    panel.displayed = panel.rows[0]
    panel.note.SetValue(panel.displayed.note)
    row = panel.displayed
    before = panel._recovery_store.path.read_bytes()
    assert not draft.matches(row) and draft.source_matches(row)
    chooser.GetSelection.return_value = 0

    first, second = Mock(), Mock()
    text_control = Mock()
    factories = {
        'Dialog': Mock(side_effect=[first, second]),
        'BoxSizer': Mock(return_value=Mock()),
        'StaticText': Mock(return_value=Mock()),
        'TextCtrl': Mock(return_value=text_control),
        'Button': Mock(return_value=Mock()),
    }
    for name, factory in factories.items():
        monkeypatch.setattr(wx, name, factory, raising=False)
    for name in ('VERTICAL', 'EXPAND', 'ALL', 'TE_MULTILINE', 'TE_READONLY', 'ALIGN_RIGHT'):
        monkeypatch.setattr(wx, name, 1, raising=False)
    fail_at = None
    if boundary is not None:
        fail_at = (factories[boundary] if boundary in factories else
                   text_control.SetFocus if boundary == 'SetFocus' else getattr(first, boundary))
        fail_at.side_effect = RuntimeError('synthetic native construction failure')

    def assert_retained():
        assert panel.note.GetValue() == row.note and panel.displayed == row
        assert app.evidence(panel.workspace, panel.topic)[0] == row
        assert panel._recovery_store.path.read_bytes() == before
        assert panel._recovery_store.get(*draft.key) == draft

    panel.recover_draft()
    assert_retained()
    first.Destroy.assert_called_once_with()
    if boundary is None:
        first.ShowModal.assert_called_once_with()
    elif boundary != 'ShowModal':
        first.ShowModal.assert_not_called()
    if fail_at is not None:
        assert 'Recovery unavailable' in panel.status.GetValue()
        assert panel.status.focused
        fail_at.side_effect = None
        panel.recover_draft()
        second.ShowModal.assert_called_once_with()
        second.Destroy.assert_called_once_with()
        assert_retained()
    assert 'Earlier recovery copy retained' in panel.status.GetValue()


@pytest.mark.parametrize('boundary,choice', [
    ('edit_aba', 0), ('edit_aba', 1), ('epoch', 0), ('epoch', 1),
    ('snapshot_read_failure', 0), ('retired_exception', 0), ('review_retired', 0),
    ('normal', 0), ('normal', 1),
])
def test_recovery_choice_is_bound_to_original_view_and_edit_generation(
        recovery, boundary, choice):
    panel, app, chooser, wx, _ = recovery
    draft = panel._recovery_store.checkpoint(panel.displayed, 'Earlier draft — {literal} 🚂')
    if boundary == 'review_retired':
        with app.evidence_transaction(panel.workspace) as service:
            service.edit_note(panel.topic, panel.displayed.evidence_id, 'New saved note')
    # Reopen the real persisted library and draft store before exercising the UI.
    app = LibraryApp(app.root)
    panel.transaction = lambda: app.evidence_transaction(panel.workspace)
    panel.rows = app.evidence(panel.workspace, panel.topic)
    panel.displayed = row = panel.rows[0]
    panel.note.SetValue(row.note)
    panel._recovery_store = EvidenceDrafts(app.root)
    store = panel._recovery_store
    original = store.path.read_bytes()
    chooser.GetSelection.return_value = choice

    def retire_view():
        panel._evidence_epoch += 1
        panel.status.SetValue('New view status')

    if boundary == 'edit_aba':
        def modal():
            for value in ('Intervening edit', row.note):
                panel.note.SetValue(value)
                panel._recovery_edited(SimpleNamespace(Skip=Mock()))
            return wx.ID_OK
        chooser.ShowModal.side_effect = modal
    elif boundary in ('epoch', 'retired_exception'):
        def modal():
            retire_view()
            if boundary == 'retired_exception':
                raise RuntimeError('Old modal failed')
            return wx.ID_OK
        chooser.ShowModal.side_effect = modal
    elif boundary == 'review_retired':
        panel._review_recovery_copy.side_effect = lambda _draft: retire_view()
    elif boundary == 'snapshot_read_failure':
        panel.note.GetValue = Mock(side_effect=[row.note, RuntimeError('Snapshot read failed')])

    panel.recover_draft()
    assert app.evidence(panel.workspace, panel.topic)[0] == row
    if boundary == 'normal':
        chooser.Destroy.assert_called_once_with()
        assert panel.note.GetValue() == (draft.text if choice == 0 else row.note)
        assert store.get(*draft.key) == (draft if choice == 0 else None)
        return
    if boundary == 'snapshot_read_failure':
        wx.SingleChoiceDialog.assert_not_called()
        chooser.Destroy.assert_not_called()
        panel.note.GetValue = lambda: panel.note.value
    else:
        chooser.Destroy.assert_called_once_with()
    assert panel.note.GetValue() == row.note
    assert store.path.read_bytes() == original and store.get(*draft.key) == draft
    if boundary in ('epoch', 'retired_exception', 'review_retired'):
        assert panel.status.GetValue() == 'New view status'
        assert not panel.status.focused
    if boundary == 'review_retired':
        panel._review_recovery_copy.assert_called_once_with(draft)
        return

    # A new explicit decision must still be able to recover the same old bytes.
    chooser.ShowModal.side_effect = None
    chooser.ShowModal.return_value = wx.ID_OK
    chooser.GetSelection.return_value = 0
    panel.recover_draft()
    assert panel.note.GetValue() == draft.text
    assert store.path.read_bytes() == original
    assert app.evidence(panel.workspace, panel.topic)[0] == row
