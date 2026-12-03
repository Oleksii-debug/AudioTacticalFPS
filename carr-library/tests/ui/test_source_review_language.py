"""UK/EN PDF review presentation over the actual source and review boundary."""
from pathlib import Path
from string import Formatter
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import source_review as ui
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.ui.test_source_review import pdf_case, session, reviews, frame_for, fake_wx


def captured_wx():
    wx = fake_wx()
    def capture(kind, base):
        class Control(base):
            def __init__(self, *args, **kwargs):
                self.kind = kind
                self.parent = args[0] if args else None
                self.identity = args[1] if len(args) > 1 else None
                self.style = kwargs.get('style', 0)
                self.title = kwargs.get('title', '')
                super().__init__(*args, **kwargs)
        return Control
    for name in ('Dialog', 'TextCtrl', 'StaticText', 'Button', 'CheckBox', 'BoxSizer'):
        setattr(wx, name, capture(name, getattr(wx, name)))
    return wx


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_full_review_has_native_captions_exact_source_and_safe_defaults(pdf_case, language):
    wx = captured_wx()
    current = session(pdf_case)
    before = (current.page, pdf_case.source.read_bytes())
    parent = SimpleNamespace(ui_language=language)
    tr = dialog_translator(parent, ui._UK)
    view = ui.ReviewDialog(wx, parent, current, Mock())
    assert view.dialog.title == ('Незалежна перевірка тексту PDF'
        if language == 'uk' else 'Independent PDF text review')
    named = {getattr(control, 'name', None): control for control in wx.created}
    for name in ('Independent review instructions', 'Full extracted PDF page text',
                 "Independent reviewer's name or reference", 'Source review status'):
        control = named[tr(name)]
        previous = wx.created[wx.created.index(control) - 1]
        assert previous.kind == 'StaticText' and previous.parent is control.parent
        assert previous.label == control.name == tr(name)
    guidance = named[tr('Independent review instructions')]
    reader = named[tr('Full extracted PDF page text')]
    assert guidance.style == reader.style == wx.TE_READONLY | wx.TE_MULTILINE
    assert guidance.value == tr(ui.REVIEW_GUIDANCE) and guidance.focused
    assert reader.value == current.page.preview and '$(this is data)' in reader.value
    assert view.status.style == wx.TE_READONLY | wx.TE_MULTILINE
    assert view.status.value == tr('Unverified. No independent text review is recorded.')
    assert view.reviewer.value == '' and view.confirmed.value is False and not view.record.enabled
    cancel, = [control for control in wx.created if control.default]
    assert cancel.label == tr('&Leave unchanged') and cancel.identity == wx.ID_CANCEL
    assert view.dialog.escape_id == wx.ID_CANCEL
    labels = [control.label for control in wx.created if control.kind == 'Button']
    mnemonics = [label.split('&', 1)[1][0].casefold() for label in labels if '&' in label]
    assert len(mnemonics) == len(labels) == len(set(mnemonics))
    assert view.show() is None and view.dialog.destroyed
    assert (current.page, pdf_case.source.read_bytes()) == before and reviews(pdf_case) == ()


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
@pytest.mark.parametrize('state', ['unverified', 'reviewed', 'revoked'])
def test_review_status_formats_literal_reviewer_without_changing_stored_status(pdf_case, language, state):
    reviewer = 'Review left unchanged. {reviewer} & Ім’я'
    if state != 'unverified':
        session(pdf_case).approve(reviewer, confirmed=True)
    if state == 'revoked':
        session(pdf_case).revoke(confirmed=True)
    current = session(pdf_case)
    before = (current.page.status, reviews(pdf_case))
    parent = SimpleNamespace(ui_language=language)
    tr = dialog_translator(parent, ui._UK)
    view = ui.ReviewDialog(captured_wx(), parent, current, Mock())
    assert current.page.state == state
    if state == 'reviewed':
        assert view.status.value == tr(
            'Independent text review recorded by {reviewer}. '
            'Use Revoke selected PDF page review to withdraw it.', reviewer=reviewer)
        assert reviewer in view.status.value
    else:
        assert view.status.value == tr(current.page.status)
    if language != 'uk':
        assert view.status.value == current.page.status
    assert view.reviewer.enabled is (state == 'unverified')
    assert view.confirmed.enabled is (state == 'unverified')
    assert not view.record.enabled
    assert view.show() is None
    assert (current.page.status, reviews(pdf_case)) == before


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('confirmation', [False, 1, True])
def test_exact_confirmation_returns_only_literal_decision_and_does_not_write(pdf_case, language, confirmation):
    wx = captured_wx()
    parent = SimpleNamespace(ui_language=language)
    tr = dialog_translator(parent, ui._UK)
    guard = Mock()
    view = ui.ReviewDialog(wx, parent, session(pdf_case), guard)
    reviewer = ' Перевіряльник {page} & Review left unchanged. '
    view.reviewer.SetValue(reviewer)
    view.confirmed.SetValue(confirmation)
    view._update()
    assert view.record.enabled is (confirmation is True)
    view._accept()
    guard.assert_called_once_with()
    if confirmation is True:
        assert view.decision == reviewer.strip()
        assert view.show() == reviewer.strip()
    else:
        assert view.decision is None and view.show() is None
        assert view.status.value == tr(
            'An independent comparison must be confirmed before recording a review.')
        assert view.status.focused
    assert reviews(pdf_case) == ()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_open_original_keeps_exact_viewing_copy_and_resets_confirmation(pdf_case, language):
    wx = captured_wx()
    wx.LaunchDefaultApplication = Mock(return_value=True)
    parent = SimpleNamespace(ui_language=language)
    tr = dialog_translator(parent, ui._UK)
    view = ui.ReviewDialog(wx, parent, session(pdf_case), Mock())
    view.reviewer.SetValue('Окремий перевіряльник')
    view.confirmed.SetValue(True)
    view._update()
    assert view.record.enabled
    view._open_original()
    assert view.confirmed.value is False and not view.record.enabled
    opened = Path(wx.LaunchDefaultApplication.call_args.args[0])
    retained = pdf_case.app.assets.resolve(pdf_case.imported['asset'])
    assert opened.parent == pdf_case.app.root / 'source-views'
    assert opened != retained and not opened.samefile(retained)
    assert opened.read_bytes() == retained.read_bytes() == pdf_case.source.read_bytes()
    assert view.status.value == tr(
        'Original opened. Compare physical PDF page {page} with the full extracted text.', page=1)
    assert view.show() is None and reviews(pdf_case) == ()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('known', [False, True])
def test_changed_selection_never_accepts_and_only_fixed_error_is_translated(pdf_case, language, known):
    parent = SimpleNamespace(ui_language=language)
    tr = dialog_translator(parent, ui._UK)
    message = ('The selected result changed. Open its review again.'
        if known else 'Original {owner} & Перевірка: no substitution')
    guard = Mock(side_effect=ValueError(message))
    view = ui.ReviewDialog(captured_wx(), parent, session(pdf_case), guard)
    view.reviewer.SetValue('Reviewer {raw}')
    view.confirmed.SetValue(True)
    view._accept()
    assert view.decision is None and view.status.value == tr(message)
    assert view.status.focused and view.show() is None and reviews(pdf_case) == ()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cancel_reads_language_at_invocation_and_preserves_source_and_focus(pdf_case, language):
    frame, panel = frame_for(pdf_case)
    frame.ui_language = 'en'
    factory = Mock(return_value=SimpleNamespace(show=lambda: None))
    actions = ui.SourceReviewActions(frame, SimpleNamespace(), dialog_factory=factory)
    frame.ui_language = language
    tr = dialog_translator(frame, ui._UK)
    before = pdf_case.source.read_bytes()
    actions.review()
    frame.run_job.assert_not_called()
    panel.grid.control.SetFocus.assert_called_once_with()
    assert frame.report.call_args.args == (tr(
        'Review left unchanged. The extracted text remains available for reading.'),)
    assert pdf_case.source.read_bytes() == before and reviews(pdf_case) == ()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_actual_review_job_preserves_reviewer_authority_and_localizes_completion(pdf_case, language):
    frame, panel = frame_for(pdf_case)
    frame.ui_language = language
    tr = dialog_translator(frame, ui._UK)
    reviewer = 'Review left unchanged. {reviewer} & literal'
    factory = Mock(return_value=SimpleNamespace(show=lambda: reviewer))
    ui.SourceReviewActions(frame, SimpleNamespace(), dialog_factory=factory).review()
    label, work, done = frame.run_job.call_args.args
    assert label == tr('Recording independent PDF text review')
    assert reviews(pdf_case) == ()
    done(work())
    assert reviews(pdf_case) == ((reviewer, 1),)
    assert panel.results == {} and panel._context_epoch == 2
    assert frame.report.call_args.args == (tr(
        'Independent text review recorded. Search again to load its current status. '
        'Printed page numbering was not approved.'),)
    panel.status.ChangeValue.assert_called_once_with(frame.report.call_args.args[0])


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('decision', ['no', 'cancel', 'yes'])
def test_revocation_requires_exact_yes_and_keeps_default_no(pdf_case, language, decision):
    reviewer = 'Reviewer {original} & retained'
    session(pdf_case).approve(reviewer, confirmed=True)
    frame, panel = frame_for(pdf_case)
    frame.ui_language = language
    tr = dialog_translator(frame, ui._UK)
    wx = captured_wx()
    result = {'no': wx.ID_NO, 'cancel': wx.ID_CANCEL, 'yes': wx.ID_YES}[decision]
    native = SimpleNamespace(ShowModal=Mock(return_value=result),
        Destroy=Mock(), SetYesNoLabels=Mock())
    wx.MessageDialog = Mock(return_value=native)
    before = pdf_case.source.read_bytes()
    ui.SourceReviewActions(frame, wx).revoke()
    args = wx.MessageDialog.call_args.args
    assert args[0] is frame and args[2] == tr('Revoke selected PDF page review')
    assert args[3] == wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING
    assert args[1] == tr(
        'Revoke the independent text review for physical PDF page {page}?\n\n'
        'Its quotations will require review before copying or exporting. '
        'The existing approval cannot be reinstated here. Original text and research notes are kept.', page=1)
    native.SetYesNoLabels.assert_called_once_with(tr('&Revoke review'), tr('&Leave unchanged'))
    native.Destroy.assert_called_once_with()
    assert reviews(pdf_case) == ((reviewer, 1),)
    if decision == 'yes':
        label, work, done = frame.run_job.call_args.args
        assert label == tr('Revoking independent PDF text review')
        done(work())
        assert reviews(pdf_case) == ((reviewer, 0),)
        assert frame.report.call_args.args == (tr(
            'Independent text review revoked. Search again to load its current status. '
            'Existing source text and notes were kept.'),)
    else:
        frame.run_job.assert_not_called()
        panel.grid.control.SetFocus.assert_called_once_with()
        assert frame.report.call_args.args == (tr('Review left unchanged.'),)
    assert pdf_case.source.read_bytes() == before


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('operation', ['review', 'revoke'])
def test_changed_root_after_explicit_review_keeps_all_writes_blocked(pdf_case, language, operation):
    if operation == 'revoke':
        session(pdf_case).approve('Existing reviewer', confirmed=True)
    before = reviews(pdf_case)
    frame, panel = frame_for(pdf_case)
    frame.ui_language = language
    tr = dialog_translator(frame, ui._UK)
    wx = captured_wx()
    def changed():
        frame.library = object()
        return 'New reviewer' if operation == 'review' else wx.ID_YES
    if operation == 'review':
        factory = Mock(return_value=SimpleNamespace(show=changed))
        actions = ui.SourceReviewActions(frame, wx, dialog_factory=factory)
    else:
        wx.MessageDialog = Mock(return_value=SimpleNamespace(
            ShowModal=changed, Destroy=Mock(), SetYesNoLabels=Mock()))
        actions = ui.SourceReviewActions(frame, wx)
    getattr(actions, operation)()
    frame.run_job.assert_not_called()
    error = tr('The library data location changed. Open the source review again.')
    prefix = 'Review not recorded: {error}' if operation == 'review' else 'Review not revoked: {error}'
    assert frame.report.call_args.args == (tr(prefix, error=error),)
    assert reviews(pdf_case) == before


def test_localized_review_templates_preserve_placeholder_names_and_unknown_literal_data():
    formatter = Formatter()
    fields = lambda value: sorted((name, spec, conversion)
        for _, name, spec, conversion in formatter.parse(value) if name is not None)
    english = dialog_translator(SimpleNamespace(ui_language='en'), ui._UK)
    ukrainian = dialog_translator(SimpleNamespace(ui_language='uk'), ui._UK)
    for original, translated in ui._UK.items():
        assert english(original) == original
        assert fields(original) == fields(translated), original
    assert ukrainian('Source {literal} & незалежний текст') == 'Source {literal} & незалежний текст'
