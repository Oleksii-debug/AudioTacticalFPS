"""Remote task review handlers; native keyboard/NVDA evidence is separate."""
from types import SimpleNamespace
from unittest.mock import Mock
from threading import Event
import pytest
from carr_library.remote_transcription import RemoteReview
from carr_library.ui import remote_transcription_dialog as ui
from carr_library.ui.studio_dialog_language import dialog_translator


def review():
    return RemoteReview('1' * 32, '2' * 64, 'account', 'Reviewed account', '3' * 64,
        '4' * 64, 'explicitly-selected.wav', '5' * 64, 4096, 'uk', 'scribe_v2',
        'https://api.elevenlabs.io/v1', 'Selected task', 123456, 200000, 'EUR', 'APPROVED_REMOTE')


class Text:
    def __init__(self):
        self.value, self.focused = '', False
    def ChangeValue(self, value):
        self.value = value
    def SetFocus(self):
        self.focused = True


def handler(tmp_path, *, answer='no'):
    result = ui.RemoteTranscriptionDialog.__new__(ui.RemoteTranscriptionDialog)
    result.review, result.result, result.profile = review(), None, SimpleNamespace(fingerprint='3' * 64)
    result.policy, result.recorded_job = object(), None
    result.root, result.project = tmp_path, 'library'
    result.profiles, result.rows = (result.profile,), ()
    result.service = SimpleNamespace(run=Mock(), review=Mock(return_value=result.review))
    result.preferences = SimpleNamespace(record_job_review=Mock(), task=Mock(return_value=(result.profile, result.policy)))
    result.dialog, result.controls, result.report = object(), Mock(), Mock()
    result.review_output, result.transcript = Text(), Text()
    result.t = dialog_translator(SimpleNamespace(ui_language='en'), ui._UK)
    result.session = SimpleNamespace(busy=False, guard=Mock(), current=Mock(return_value=True),
        request_close=Mock(), submit=Mock(), stopped=lambda: False)
    prompts = []
    class Prompt:
        def __init__(self, parent, text, title, style):
            self.parent, self.text, self.title, self.style = parent, text, title, style
            self.destroyed = False
            prompts.append(self)
        def ShowModal(self):
            return 6 if answer == 'yes' else 7
        def Destroy(self):
            self.destroyed = True
    result.wx = SimpleNamespace(MessageDialog=Prompt, YES_NO=2, NO_DEFAULT=4, ICON_QUESTION=8, ID_YES=6)
    return result, prompts


@pytest.mark.parametrize('value,expected', [('0.000001', 1), ('0.123456', 123456), ('1', 1000000),
    ('1000000', 10**12), ('0001.20', 1200000)])
def test_cost_entry_uses_exact_currency_units_without_float_rounding(value, expected):
    assert ui.amount_micros(value) == expected


@pytest.mark.parametrize('value', ['', '0', '-1', 'NaN', 'Infinity', '1e1000000000',
    '0.0000001', '1000000.000001', '1,50', '1.0000000'])
def test_cost_review_rejects_nonpositive_unbounded_or_ambiguous_values(value):
    with pytest.raises(ValueError):
        ui.amount_micros(value)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_review_discloses_exact_source_account_cost_and_retention_in_both_languages(language):
    translate = dialog_translator(SimpleNamespace(ui_language=language), ui._UK)
    value = ui.review_text(review(), translate)
    for token in ('Reviewed account', 'explicitly-selected.wav', '5' * 64, '4096', 'scribe_v2',
                  'https://api.elevenlabs.io/v1', '0.123456 EUR', '0.2 EUR', 'TXT', 'JSON', 'ElevenLabs'):
        assert token in value
    assert (('enterprise zero retention' in value) if language == 'en' else 'не ввімкнено' in value)


def test_send_is_native_default_no_and_no_or_close_has_no_worker_or_review_record(tmp_path):
    dialog, prompts = handler(tmp_path)
    dialog.send()
    assert len(prompts) == 1 and prompts[0].destroyed
    assert prompts[0].style & dialog.wx.NO_DEFAULT
    assert prompts[0].text == ui.review_text(dialog.review, dialog.t)
    dialog.session.submit.assert_not_called()
    dialog.preferences.record_job_review.assert_not_called()
    dialog.service.run.assert_not_called()


def test_yes_records_exact_review_then_calls_owned_worker_service_with_current_policy(tmp_path):
    dialog, prompts = handler(tmp_path, answer='yes')
    dialog.send()
    dialog.service.run.assert_not_called()
    operation = dialog.session.submit.call_args.args[1]
    operation()
    approval = dialog.review.approval(confirmed=True)
    dialog.preferences.record_job_review.assert_called_once_with(dialog.policy, dialog.profile,
        'stt', approval, operation=dialog.review.job_id)
    dialog.service.run.assert_called_once_with(dialog.review, approval=approval,
        task_policy=dialog.policy, preference_store=dialog.preferences, cancelled=dialog.session.stopped)
    assert dialog.recorded_job == dialog.review.job_id


@pytest.mark.parametrize('after_prompt', [False, True])
def test_library_change_during_confirmation_closes_without_dispatch_or_uncaught_event(tmp_path, after_prompt):
    dialog, prompts = handler(tmp_path, answer='yes')
    dialog.session.guard.side_effect = ([None, InterruptedError('The selected library changed.')]
                                       if after_prompt else InterruptedError('The selected library changed.'))
    dialog.session.current.return_value = False
    dialog.send()
    assert len(prompts) == int(after_prompt)
    dialog.session.submit.assert_not_called()
    dialog.preferences.record_job_review.assert_not_called()
    dialog.session.request_close.assert_called_once()
    assert 'selected library changed' in dialog.report.call_args.args[0]


def test_durable_review_publication_failure_never_dispatches(tmp_path):
    dialog, _ = handler(tmp_path, answer='yes')
    dialog.preferences.record_job_review.side_effect = ValueError('Retain and review the published record.')
    dialog.send()
    with pytest.raises(ValueError):
        dialog.session.submit.call_args.args[1]()
    dialog.service.run.assert_not_called()


def test_parent_destruction_cancels_the_session_using_the_captured_native_dialog_id(tmp_path):
    dialog, _ = handler(tmp_path)
    dialog.buttons = {name: SimpleNamespace(Bind=Mock()) for name in
        ('file', 'new', 'prepare', 'send', 'refresh', 'load', 'export', 'stop', 'close')}
    dialog.saved = SimpleNamespace(Bind=Mock())
    dialog.dialog = SimpleNamespace(GetId=lambda: 42, Bind=Mock())
    dialog.session.cancel, dialog.session.closed = Event(), False
    dialog.wx.EVT_BUTTON, dialog.wx.EVT_LISTBOX = 1, 2
    dialog.wx.EVT_CLOSE, dialog.wx.EVT_WINDOW_DESTROY = 3, 4
    dialog._bind()
    destroyed = next(call.args[1] for call in dialog.dialog.Bind.call_args_list if call.args[0] == 4)
    unrelated = SimpleNamespace(GetId=lambda: 99, Skip=Mock())
    destroyed(unrelated)
    assert not dialog.session.closed and not dialog.session.cancel.is_set()
    final = SimpleNamespace(GetId=lambda: 42, Skip=Mock(), GetEventObject=Mock(return_value=object()))
    destroyed(final)
    assert dialog.session.closed and dialog.session.cancel.is_set()
    final.GetEventObject.assert_not_called()
    final.Skip.assert_called_once()


@pytest.mark.parametrize('already_recorded', [False, True])
def test_reopened_prepared_job_has_truthful_resume_or_new_job_status_and_never_runs(tmp_path, already_recorded):
    dialog, _ = handler(tmp_path)
    dialog.rows = ({'id': dialog.review.job_id, 'state': 'prepared', 'historical': False},)
    dialog.saved = SimpleNamespace(GetSelection=lambda: 0)
    if already_recorded:
        folder = tmp_path / 'api-task-reviews'
        folder.mkdir()
        (folder / (dialog.review.job_id + '.json')).write_text('{}')
    dialog.load()
    _, operation, complete = dialog.session.submit.call_args.args
    complete(operation())
    dialog.service.run.assert_not_called()
    dialog.preferences.record_job_review.assert_not_called()
    if already_recorded:
        assert dialog.policy is None
        dialog.preferences.task.assert_not_called()
        assert 'prepare a new job' in dialog.report.call_args.args[0]
    else:
        assert dialog.policy is not None
        assert 'fresh explicit confirmation' in dialog.report.call_args.args[0]
