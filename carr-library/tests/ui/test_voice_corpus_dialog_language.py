"""Voice-corpus presentation and real reviewed-copy contracts; native wx is separate."""
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
from string import Formatter
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio import player, voiceworkshop_review
from carr_library.ui import research_actions
from carr_library.ui import speech_preparation
from carr_library.ui import voice_corpus_dialog as ui
from carr_library.ui.studio_dialog_language import dialog_translator


def parent(language):
    frame = SimpleNamespace(ui_language=language)
    return SimpleNamespace(GetParent=lambda: frame)


def studio(language):
    return SimpleNamespace(dialog=parent(language), busy=False, closed=False,
        cancelled=threading.Event(), operation_progress=None, _run=Mock(), _message=Mock(),
        controller=SimpleNamespace(ffmpeg=Path('Decoder {original}'),
            _resource_broker=Mock(return_value=SimpleNamespace(
                reserve=lambda *args, **kwargs: nullcontext(SimpleNamespace(cancelled=lambda: False))))))


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
@pytest.mark.parametrize('file_picker', [False, True])
@pytest.mark.parametrize('accepted', [False, True])
def test_corpus_path_chooser_localizes_caption_and_keeps_path(language, file_picker, accepted):
    view = studio(language)
    exact = str(Path('Private {user} & дані') / 'original.json')
    picker = SimpleNamespace(ShowModal=lambda: int(accepted), GetPath=Mock(return_value=exact), Destroy=Mock())
    create = Mock(return_value=picker)
    view.wx = SimpleNamespace(DirDialog=create, FileDialog=create,
        DD_DIR_MUST_EXIST=2, FD_OPEN=4, FD_FILE_MUST_EXIST=8, ID_OK=1)
    message = 'Choose the VoiceWorkshop candidate or reviewed JSON'
    wildcard = 'JSON files (*.json)|*.json' if file_picker else None
    assert ui._choose_path(view, message, wildcard=wildcard) == (Path(exact) if accepted else None)
    assert create.call_args.args[1] == (
        'Виберіть JSON зі зразками VoiceWorkshop або перевірену копію' if language == 'uk' else message)
    assert create.call_args.kwargs['style'] == (12 if file_picker else 2)
    if file_picker:
        assert create.call_args.kwargs['wildcard'].split('|')[1::2] == ['*.json']
    assert picker.GetPath.call_count == int(accepted)
    picker.Destroy.assert_called_once()


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
@pytest.mark.parametrize('accepted', [False, True])
def test_kx47_chooser_uses_owning_language_and_preserves_cancel(language, accepted):
    exact = str(Path('KX-47 {private} & Україна'))
    picker = SimpleNamespace(ShowModal=lambda: int(accepted), GetPath=Mock(return_value=exact), Destroy=Mock())
    create = Mock(return_value=picker)
    wx = SimpleNamespace(DirDialog=create, DD_DIR_MUST_EXIST=2, ID_OK=1)
    assert speech_preparation.choose_kx47_installation(parent(language), wx) == (
        Path(exact) if accepted else None)
    assert create.call_args.args[1] == ('Виберіть наявну локальну інсталяцію KX-47'
        if language == 'uk' else 'Choose the existing local KX-47 installation')
    assert create.call_args.kwargs == {'style': 2}
    assert picker.GetPath.call_count == int(accepted)
    picker.Destroy.assert_called_once()


def test_fixed_templates_preserve_format_fields_and_filter_patterns():
    formatter = Formatter()
    t = dialog_translator(parent('en'), ui._UK)
    for original, translated in ui._UK.items():
        fields = lambda value: sorted((name, spec, conversion)
            for _, name, spec, conversion in formatter.parse(value) if name is not None)
        assert fields(original) == fields(translated), original
        assert t(original) == original
        if '|' in original:
            assert original.split('|')[1::2] == translated.split('|')[1::2]
    assert dialog_translator(parent('uk'), ui._UK)('User {original}') == 'User {original}'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', [0, 1])
def test_review_mode_indices_and_original_inputs_survive_translation(monkeypatch, tmp_path, language, mode):
    view = studio(language)
    dialogs = SimpleNamespace(choose=Mock(return_value=mode), fields=Mock())
    monkeypatch.setattr(research_actions, 'NativeDialogs', lambda: dialogs)
    source, audio = tmp_path / 'Candidate {user}.json', tmp_path / 'Audio {user}'
    paths = iter((source, audio))
    monkeypatch.setattr(ui, '_choose_path', lambda *args, **kwargs: next(paths))
    review = object()
    create = Mock(return_value=review)
    monkeypatch.setattr(voiceworkshop_review, 'VoiceWorkshopReview', create)
    display = Mock()
    monkeypatch.setattr(ui, 'show_voice_corpus_review', display)
    ui.show_voice_corpus(view)
    title, prompt, choices = dialogs.choose.call_args.args[1:]
    assert title == ('Корпус VoiceWorkshop' if language == 'uk' else 'VoiceWorkshop corpus')
    assert len(choices) == 6
    assert choices[mode] == (('Перевірити список зразків', 'Продовжити перевірку збереженої копії')[mode]
        if language == 'uk' else ('Review a candidate list', 'Continue a reviewed copy')[mode])
    label, work, done = view._run.call_args.args
    assert label == ('Відкриття локальної перевірки VoiceWorkshop'
        if language == 'uk' else 'Opening the local VoiceWorkshop review')
    done(work())
    create.assert_called_once_with(source, audio, continue_copy=mode == 1)
    display.assert_called_once_with(view, review)
    dialogs.fields.assert_not_called()
    error = ValueError('Voice corpus review {raw} & exact')
    view._run.call_args.kwargs['failed'](error)
    message = view._message.call_args.args[0]
    assert message.endswith(str(error))
    assert message.startswith('Операцію з голосовим корпусом не завершено:' if language == 'uk'
        else 'Voice corpus operation not completed:')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', [2, 3, 4])
def test_audit_and_export_keep_field_ids_arguments_and_report_values(monkeypatch, tmp_path, language, mode):
    view = studio(language)
    fields = {'speaker': 'Speaker {user} & Мовець', 'folder': 'Output {user}'}
    dialogs = SimpleNamespace(choose=Mock(return_value=mode), fields=Mock(return_value=fields))
    monkeypatch.setattr(research_actions, 'NativeDialogs', lambda: dialogs)
    source, audio = tmp_path / 'Candidate {user}.json', tmp_path / 'Audio {user}'
    split, installation, output = (tmp_path / name for name in ('train {user}', 'VoiceWorkshop {user}', 'Output'))
    paths = iter((source, audio, *((split,) if mode == 3 else
                                  (installation, output) if mode == 4 else ())))
    monkeypatch.setattr(ui, '_choose_path', lambda *args, **kwargs: next(paths))
    result = dict(reviewed_unique_clips=4, sessions=['session {1}', 'session {2}'],
        total_seconds=150, unapproved_rows=2, approvals_with_audio_fingerprint=4,
        exported_split=dict(train=dict(seconds=120), dev=dict(seconds=30),
            pilot=dict(train_shortfall_seconds=60, held_out_shortfall_seconds=30,
                       languages_without_held_out_audio=['uk', 'en-us'],
                       shared_normalized_prompts=2)))
    before = deepcopy(result)
    audit = Mock(return_value=result)
    export = Mock(return_value=result)
    monkeypatch.setattr(voiceworkshop_review, 'audit_voiceworkshop_review', audit)
    monkeypatch.setattr(voiceworkshop_review, 'export_voiceworkshop_corpus', export)
    ui.show_voice_corpus(view)
    requested = dialogs.fields.call_args.args[2]
    assert tuple(row[0] for row in requested) == (('speaker', 'folder') if mode == 4 else ('speaker',))
    assert requested[0][2:] == ('', False)
    assert requested[0][1] == ('Точна мітка мовця, який дозволив використання запису'
        if language == 'uk' else 'Exact label of the authorized speaker')
    if mode == 4:
        assert requested[1][2:] == ('reviewed-voice-corpus', False)
    label, work, done = view._run.call_args.args
    done(work())
    if mode == 4:
        audit.assert_not_called()
        assert export.call_args.args == (source, audio, fields['speaker'], installation, output / fields['folder'])
        assert export.call_args.kwargs['ffmpeg'] == view.controller.ffmpeg
    else:
        export.assert_not_called()
        assert audit.call_args.args == (source, audio, fields['speaker'])
        assert audit.call_args.kwargs['training_dir'] == (split if mode == 3 else None)
    message = view._message.call_args.args[0]
    assert message.startswith('Затверджених унікальних фрагментів: 4.' if language == 'uk'
        else 'Approved unique clips 4.')
    assert '2.5' in message and 'uk, en-us' in message and '1.0' in message and '0.5' in message
    if mode == 4:
        assert message.endswith(str(output / fields['folder']))
    assert result == before and fields['speaker'] == 'Speaker {user} & Мовець'
    assert view._message.call_args.kwargs == {'focus': True}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_comparison_keeps_recordings_transcripts_and_numeric_scores(monkeypatch, tmp_path, language):
    view = studio(language)
    reference, candidate, installation, output = (tmp_path / name for name in
        ('Reference {original}.wav', 'Candidate {original}.wav', 'Workshop', 'Reports'))
    paths = iter((reference, candidate, installation, output))
    monkeypatch.setattr(ui, '_choose_path', lambda *args, **kwargs: next(paths))
    fields = dict(folder='Comparison {user}', reference_text=' Ref {original}.json ',
                  candidate_text=' Candidate {original}.json ')
    dialogs = SimpleNamespace(fields=Mock(return_value=fields))
    result = dict(observed_speed_ratio=1.25, median_pitch_ratio=None,
        reference_pause_median_s=.25, candidate_pause_median_s=.5,
        transcript_comparison=dict(word_edits=1, reference_words=4, character_edits=2, reference_characters=20))
    compare = Mock(return_value=result)
    monkeypatch.setattr(voiceworkshop_review, 'compare_voiceworkshop_delivery', compare)
    ui._show_comparison(view, dialogs)
    requested = dialogs.fields.call_args.args[2]
    assert [field[0] for field in requested] == ['folder', 'reference_text', 'candidate_text']
    assert requested[0][2] == 'voice-comparison'
    label, work, done = view._run.call_args.args
    done(work())
    assert compare.call_args.args == (reference, candidate, installation, output / fields['folder'])
    assert compare.call_args.kwargs['reference_transcript'] == 'Ref {original}.json'
    assert compare.call_args.kwargs['candidate_transcript'] == 'Candidate {original}.json'
    message = view._message.call_args.args[0]
    assert str(output / fields['folder'] / 'comparison.json') in message
    assert '1.250' in message and '25.0%' in message and '10.0%' in message
    assert ('Недоступно.' if language == 'uk' else 'Unavailable.') in message


class Control:
    def __init__(self, parent=None, *, label='', value='', **kwargs):
        self.parent, self.label, self.value = parent, label, value
        self.name, self.focused, self.destroyed = None, False, False
        self.bindings = {}
    def SetName(self, value): self.name = value
    def SetMaxLength(self, value): self.maximum = value
    def ChangeValue(self, value): self.value = value
    def SetValue(self, value): self.value = value
    def GetValue(self): return self.value
    def SetFocus(self): self.focused = True
    def Bind(self, event, callback, **kwargs): self.bindings[(event, kwargs.get('id'))] = callback
    def Destroy(self): self.destroyed = True
    def click(self): self.bindings[('button', None)](None)


def review_wx(monkeypatch, run, *, file_result=1, message_result=4, path='reviewed.json'):
    wx = SimpleNamespace(LEFT=1, TOP=2, ALL=4, EXPAND=8, HORIZONTAL=16, VERTICAL=32,
        DEFAULT_DIALOG_STYLE=64, RESIZE_BORDER=128, TE_READONLY=256, TE_MULTILINE=512,
        FD_SAVE=1024, YES_NO=2048, CANCEL=4096, ICON_QUESTION=8192,
        ACCEL_CTRL=1, ACCEL_SHIFT=2, WXK_ESCAPE=27, ID_OK=1, ID_CLOSE=2, ID_NO=3, ID_YES=4, ID_CANCEL=5,
        EVT_BUTTON='button', EVT_MENU='menu', EVT_CLOSE='close',
        texts=[], checks=[], buttons=[], labels=[], file_dialogs=[], prompts=[])
    class Dialog(Control):
        def __init__(self, parent, *, title, **kwargs):
            super().__init__(parent)
            self.title, self.ended = title, []
            wx.dialog = self
        def SetSizer(self, layout): self.layout = layout
        def SetAcceleratorTable(self, bindings): self.accelerators = bindings
        def EndModal(self, result): self.ended.append(result)
        def ShowModal(self): run(wx); return wx.ID_CLOSE
    def factory(collection):
        def create(*args, **kwargs):
            control = Control(*args, **kwargs)
            collection.append(control)
            return control
        return create
    def picker(parent, title, **kwargs):
        control = Control(parent)
        control.title, control.kwargs = title, kwargs
        control.ShowModal = lambda: file_result
        control.GetPath = lambda: str(path)
        wx.file_dialogs.append(control)
        return control
    def prompt(parent, message, title, style):
        control = Control(parent)
        control.message, control.title, control.style = message, title, style
        control.SetYesNoCancelLabels = lambda *labels: setattr(control, 'yes_no_cancel_labels', labels)
        control.ShowModal = lambda: message_result
        wx.prompts.append(control)
        return control
    ids = iter(range(100, 110))
    wx.Dialog, wx.BoxSizer = Dialog, lambda orientation: SimpleNamespace(Add=lambda *args: None)
    wx.StaticText, wx.TextCtrl = factory(wx.labels), factory(wx.texts)
    wx.CheckBox, wx.Button = factory(wx.checks), factory(wx.buttons)
    wx.FileDialog, wx.MessageDialog = picker, prompt
    wx.NewIdRef, wx.AcceleratorTable = lambda: next(ids), lambda values: values
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx


def real_review(tmp_path, *, state='pending'):
    audio = tmp_path / 'Audio'
    audio.mkdir()
    source = tmp_path / 'Candidate {original}.json'
    row = dict(id='take-1', session='pending {original session}', speaker='Reviewed speaker label {user}',
        language_id='en-us', text='Verbatim words {original} & дослівно', review_status=state,
        audio_path=str(audio / 'Original.wav'), speaker_verified=False, text_verified=False, clean_verified=False)
    source.write_text(json.dumps([row], ensure_ascii=False), encoding='utf-8')
    return voiceworkshop_review.VoiceWorkshopReview(source, audio), row, source.read_bytes()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_review_labels_shortcut_and_real_copy_preserve_user_data(monkeypatch, tmp_path, language):
    review, row, original = real_review(tmp_path)
    target = tmp_path / 'Reviewed {original}.json'
    def interact(wx):
        assert wx.dialog.title == ('Перевірка голосового корпусу' if language == 'uk' else 'Voice corpus review')
        assert wx.texts[0].name == ('Номер зразка, сесія та стан перевірки' if language == 'uk'
            else 'Candidate number, session and review state')
        assert wx.texts[1].value == row['speaker'] and wx.texts[2].value == 'en-us'
        assert wx.texts[3].value == row['text']
        assert row['session'] in wx.texts[0].value
        assert wx.checks[0].name == ('Мовця та дозвіл на використання цього запису підтверджено'
            if language == 'uk' else 'Speaker and permission to use this recording confirmed')
        assert all(control.label == control.name for control in wx.checks + wx.buttons)
        assert all(control.value is False for control in wx.checks)
        wx.texts[3].ChangeValue('Changed {literal} & Україна\r\nExact second line.')
        save_id, = [identity for flags, key, identity in wx.dialog.accelerators
                    if flags == wx.ACCEL_CTRL and key == ord('S')]
        wx.dialog.bindings[('menu', save_id)](None)
        assert str(target) in wx.texts[-1].value
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact, path=target)
    ui.show_voice_corpus_review(studio(language), review)
    saved = json.loads(target.read_text(encoding='utf-8'))[0]
    assert saved['speaker'] == row['speaker'] and saved['language_id'] == 'en-us'
    assert saved['text'] == 'Changed {literal} & Україна\r\nExact second line.'
    assert saved['review_status'] == 'pending'
    assert all(saved[flag] is False for flag in ('speaker_verified', 'text_verified', 'clean_verified'))
    assert review.source.read_bytes() == original and not review.dirty
    assert wx.dialog.destroyed and wx.dialog.ended == [wx.ID_CLOSE]
    assert wx.file_dialogs[0].kwargs['defaultFile'] == 'reviewed-corpus.json'
    assert wx.file_dialogs[0].kwargs['wildcard'].split('|')[1::2] == ['*.json']
    assert wx.file_dialogs[0].destroyed and not wx.prompts


@pytest.mark.parametrize(('answer', 'file_result', 'closed', 'saved'), [
    (5, 1, False, False), (3, 1, True, False), (4, 1, True, True), (4, 5, False, False),
])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_translated_unsaved_prompt_preserves_save_discard_cancel(monkeypatch, tmp_path, answer, file_result, closed, saved, language):
    review, row, original = real_review(tmp_path)
    review.dirty = True
    target = tmp_path / 'Reviewed {user}.json'
    wx = review_wx(monkeypatch, lambda wx: wx.buttons[-1].click(),
                   file_result=file_result, message_result=answer, path=target)
    ui.show_voice_corpus_review(studio(language), review)
    assert wx.prompts[0].message == ('Зберегти перевірену копію перед закриттям?' if language == 'uk'
        else 'Save the reviewed copy before closing?')
    assert wx.prompts[0].title == ('Незбережена перевірка корпусу' if language == 'uk' else 'Unsaved corpus review')
    assert wx.prompts[0].yes_no_cancel_labels == (('Так (&Y)', 'Ні (&N)', 'Скасувати (&C)')
        if language == 'uk' else ('&Yes', '&No', '&Cancel'))
    assert wx.prompts[0].style == wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION
    assert wx.prompts[0].destroyed
    assert bool(wx.dialog.ended) is closed and target.exists() is saved
    assert review.source.read_bytes() == original
    assert len(wx.file_dialogs) == int(answer == wx.ID_YES)


@pytest.mark.parametrize(('state', 'caption'), [
    ('pending', 'очікує перевірки'), ('approved', 'затверджено'),
    ('excluded', 'виключено'), ('unknown {user}', 'unknown {user}'),
])
def test_only_known_review_state_is_translated(monkeypatch, tmp_path, state, caption):
    review, row, original = real_review(tmp_path, state=state)
    def interact(wx):
        assert wx.texts[0].value == '1 із 1; сесія pending {original session}; ' + caption
        assert wx.checks[-1].value is (state == 'excluded')
    review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(studio('uk'), review)
    assert review.row(0) == row and review.source.read_bytes() == original


def test_playback_error_keeps_details_and_owned_cleanup(monkeypatch, tmp_path):
    review, row, _ = real_review(tmp_path)
    source = Path(row['audio_path'])
    source.write_bytes(b'fixture; player is an explicit double')
    playback = Mock()
    monkeypatch.setattr(player, 'WavePlayer', Mock(return_value=playback))
    request, unregister = Mock(), Mock()
    captured = {}
    def media_action(action, **kwargs):
        captured.update(kwargs)
        action()
        return request
    view = studio('uk')
    view.operation_progress = SimpleNamespace(register_player=Mock(return_value=unregister), media_action=media_action)
    def interact(wx):
        wx.buttons[3].click()
        assert wx.texts[-1].value == 'Запитано відтворення зразка 1.'
        captured['failed'](RuntimeError('Voice corpus review {exact engine detail}'))
        assert wx.texts[-1].value == 'Не вдалося відтворити зразок. Voice corpus review {exact engine detail}'
        assert captured['alive']() is True
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(view, review)
    playback.play.assert_called_once_with(source)
    request.close.assert_called_once()
    playback.close.assert_called_once()
    unregister.assert_called_once()
    assert captured['alive']() is False and wx.dialog.destroyed


@pytest.mark.parametrize('state', ['closed', 'deleted', 'deleting', 'released'])
def test_late_error_presentation_does_not_access_a_destroyed_dialog(state):
    view = studio('uk')
    translate = dialog_translator(view.dialog, ui._UK)
    class ReleasedDialog:
        def __bool__(self):
            if state == 'released':
                raise RuntimeError('native window was released')
            return state != 'deleted'
        def IsBeingDeleted(self): return state == 'deleting'
        def GetParent(self): raise AssertionError('a callback must use its captured translator')
    view.dialog, view.closed = ReleasedDialog(), state == 'closed'
    error = RuntimeError('exact worker diagnostic')
    ui._report_error(view, error, translate)
    view._message.assert_not_called()
    assert str(error) == 'exact worker diagnostic'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['immediate-failure', 'recording-hold', 'closed-host',
                                  'stopped', 'superseded', 'closed-dialog'])
def test_corpus_playback_status_owns_current_request(monkeypatch, tmp_path, language, mode):
    review, row, original = real_review(tmp_path)
    Path(row['audio_path']).write_bytes(b'synthetic; explicit player double')
    playback = Mock()
    monkeypatch.setattr(player, 'WavePlayer', Mock(return_value=playback))
    view = studio(language)
    calls, requests = [], []
    raw_error = RuntimeError('exact diagnostic {literal} & Україна')
    failure = ('Не вдалося відтворити зразок. ' if language == 'uk'
               else 'Could not play the candidate. ') + str(raw_error)
    requested = ('Запитано відтворення зразка 1.' if language == 'uk'
                 else 'Playback requested for candidate 1.')
    unavailable = ('Відтворення не розпочато, оскільки механізм прогресу більше не активний.'
                   if language == 'uk' else
                   'Playback was not started because the progress host is no longer active.')

    def media_action(action, **kwargs):
        calls.append(kwargs)
        if mode in ('immediate-failure', 'recording-hold'):
            kwargs['failed'](raw_error)
        if mode in ('recording-hold', 'closed-host'):
            return None
        request = Mock()
        requests.append(request)
        return request

    unregister = Mock()
    view.operation_progress = SimpleNamespace(register_player=Mock(return_value=unregister),
                                              media_action=media_action)
    def interact(wx):
        status = wx.texts[-1]
        wx.buttons[3].click()
        if mode in ('immediate-failure', 'recording-hold'):
            assert status.value == failure and status.focused
        elif mode == 'closed-host':
            assert status.value == unavailable and status.focused
            assert not calls[0]['alive']()
        else:
            assert status.value == requested and not status.focused
            assert calls[0]['alive']()
            if mode == 'stopped':
                playback.status.return_value = SimpleNamespace(state='stopped', error=None)
                wx.buttons[4].click()
                assert not calls[0]['alive']()
                calls[0]['failed'](raw_error)
                assert status.value == ('Відтворення зупинено.' if language == 'uk' else 'Playback stopped.')
                assert status.focused
            elif mode == 'superseded':
                wx.buttons[3].click()
                assert not calls[0]['alive']() and calls[1]['alive']()
                calls[0]['failed'](raw_error)
                assert status.value == requested and not status.focused
                calls[1]['failed'](raw_error)
                assert status.value == failure and status.focused
        wx.buttons[-1].click()

    wx = review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(view, review)
    assert all(not call['alive']() for call in calls)
    final_status = wx.texts[-1].value
    for call in calls:
        call['failed'](raw_error)
    assert wx.texts[-1].value == final_status
    assert all(request.close.call_count == 1 for request in requests)
    playback.close.assert_called_once()
    unregister.assert_called_once()
    assert review.source.read_bytes() == original and wx.dialog.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['not-started', 'stopped', 'completed', 'unconfirmed',
                                  'backend-error', 'stop-error', 'request-close-error'])
def test_explicit_corpus_stop_reports_only_confirmed_state(monkeypatch, tmp_path, language, mode):
    review, row, original = real_review(tmp_path)
    Path(row['audio_path']).write_bytes(b'synthetic; explicit player double')
    raw_error = 'exact diagnostic {literal} & Україна'
    playback = Mock()
    playback.status.return_value = SimpleNamespace(
        state={'completed': 'completed', 'unconfirmed': 'playing',
               'backend-error': 'error'}.get(mode, 'stopped'),
        error=raw_error if mode == 'backend-error' else None)
    if mode == 'stop-error':
        def fail_first_stop():
            if playback.stop.call_count == 1:
                raise RuntimeError(raw_error)
        playback.stop.side_effect = fail_first_stop
    factory = Mock(return_value=playback)
    monkeypatch.setattr(player, 'WavePlayer', factory)
    view = studio(language)
    request = Mock()
    if mode == 'request-close-error':
        request.close.side_effect = RuntimeError(raw_error)
    captured = {}
    def media_action(action, **kwargs):
        captured.update(kwargs)
        return request
    view.operation_progress = SimpleNamespace(register_player=Mock(return_value=Mock()),
                                              media_action=media_action)
    def interact(wx):
        status = wx.texts[-1]
        if mode != 'not-started':
            wx.buttons[3].click()
            assert captured['alive']()
            assert not status.focused
        wx.buttons[4].click()
        if mode == 'not-started':
            expected = ('Відтворення ще не запитувалося.' if language == 'uk'
                        else 'No playback has been requested.')
            factory.assert_not_called()
        elif mode in ('stopped', 'completed'):
            expected = 'Відтворення зупинено.' if language == 'uk' else 'Playback stopped.'
        elif mode in ('unconfirmed', 'backend-error'):
            expected = ('Зупинку відтворення не підтверджено.' if language == 'uk'
                        else 'Playback stop was not confirmed.')
            if mode == 'backend-error':
                expected += ' ' + raw_error
        else:
            expected = ('Операцію з голосовим корпусом не завершено: ' if language == 'uk'
                        else 'Voice corpus operation not completed: ') + raw_error
        assert status.value == expected and status.focused
        if mode != 'not-started':
            playback.stop.assert_called_once()
            request.close.assert_called_once()
            assert not captured['alive']()
            captured['failed'](RuntimeError('stale callback'))
            assert status.value == expected
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(view, review)
    assert wx.dialog.destroyed and review.source.read_bytes() == original
    if mode != 'not-started':
        request.close.assert_called_once()
        assert playback.stop.call_count == 3  # user stop, modal close, final cleanup
        playback.close.assert_called_once()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corpus_navigation_clears_previous_status_without_focusing_it(monkeypatch, tmp_path, language):
    review, row, original = real_review(tmp_path)
    rows = [row, dict(row, id='take-2', session='session 2')]
    source = review.source
    source.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
    original = source.read_bytes()
    review = voiceworkshop_review.VoiceWorkshopReview(source, Path(row['audio_path']).parent)
    def interact(wx):
        wx.buttons[0].click()  # first-candidate boundary sets status
        status = wx.texts[-1]
        assert status.value
        status.focused = False
        wx.texts[0].focused = False
        wx.buttons[1].click()
        assert 'session 2' in wx.texts[0].value
        assert status.value == '' and not status.focused and wx.texts[0].focused
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(studio(language), review)
    assert wx.dialog.destroyed and source.read_bytes() == original


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('route', ['button', 'shortcut'])
def test_corpus_save_as_recovers_from_external_copy_change(monkeypatch, tmp_path, language, route):
    review, row, original = real_review(tmp_path)
    old = tmp_path / 'old-reviewed.json'
    new = tmp_path / 'new-reviewed.json'
    review.save(old)
    external = [dict(row, text='External edit must survive')]
    old.write_text(json.dumps(external, ensure_ascii=False), encoding='utf-8')
    external_bytes = old.read_bytes()
    changed = 'My unsaved edit {literal} & Україна'
    def interact(wx):
        wx.texts[3].ChangeValue(changed)
        wx.buttons[5].click()
        status = wx.texts[-1]
        assert status.focused
        assert status.value == (
            'Операцію з голосовим корпусом не завершено: Перевірена копія змінилася на диску. Збережіть її в новий файл.'
            if language == 'uk' else
            'Voice corpus operation not completed: The reviewed copy changed on disk. Save to a new file.')
        assert old.read_bytes() == external_bytes and review.dirty
        if route == 'button':
            assert wx.buttons[6].name == ('Зберегти перевірену копію як (Ctrl+Shift+S)' if language == 'uk'
                else 'Save reviewed copy as (Ctrl+Shift+S)')
            wx.buttons[6].click()
        else:
            identity, = [i for flags, key, i in wx.dialog.accelerators
                         if flags == wx.ACCEL_CTRL | wx.ACCEL_SHIFT and key == ord('S')]
            wx.dialog.bindings[('menu', identity)](None)
        assert str(new) in status.value and status.focused
        assert review.output == new and not review.dirty
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact, path=new)
    ui.show_voice_corpus_review(studio(language), review)
    assert json.loads(new.read_text(encoding='utf-8'))[0]['text'] == changed
    assert old.read_bytes() == external_bytes and review.source.read_bytes() == original
    assert wx.file_dialogs[0].destroyed and wx.dialog.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corpus_save_as_cancel_keeps_pending_edit_and_existing_copy(monkeypatch, tmp_path, language):
    review, row, original = real_review(tmp_path)
    old = tmp_path / 'old-reviewed.json'
    new = tmp_path / 'new-reviewed.json'
    review.save(old)
    old_bytes = old.read_bytes()
    changed = 'Unsaved text {literal}'
    def interact(wx):
        wx.texts[3].ChangeValue(changed)
        wx.buttons[6].click()
        assert review.output == old and review.row(0)['text'] == row['text']
        assert not review.dirty and wx.texts[3].value == changed
        assert not new.exists() and old.read_bytes() == old_bytes
        wx.buttons[-1].click()
        assert wx.prompts and not wx.dialog.ended
    wx = review_wx(monkeypatch, interact, path=new, file_result=5, message_result=5)
    ui.show_voice_corpus_review(studio(language), review)
    assert wx.file_dialogs[0].destroyed and wx.dialog.destroyed
    assert review.source.read_bytes() == original and old.read_bytes() == old_bytes


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corpus_invalid_transcript_error_localizes_and_retains_edit(monkeypatch, tmp_path, language):
    review, row, original = real_review(tmp_path)
    target = tmp_path / 'new-reviewed.json'
    def interact(wx):
        wx.texts[3].ChangeValue('')
        wx.checks[1].SetValue(True)
        wx.buttons[5].click()
        assert wx.texts[-1].value == (
            'Операцію з голосовим корпусом не завершено: Введіть дослівний текст перед затвердженням транскрипту.'
            if language == 'uk' else
            'Voice corpus operation not completed: Enter the verbatim words before approving the transcript.')
        assert wx.texts[-1].focused and wx.checks[1].GetValue()
        assert not target.exists() and review.row(0) == row
    wx = review_wx(monkeypatch, interact, path=target)
    ui.show_voice_corpus_review(studio(language), review)
    assert wx.file_dialogs[0].destroyed and review.source.read_bytes() == original


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corpus_save_as_rejects_current_copy_without_committing_form(monkeypatch, tmp_path, language):
    review, row, original = real_review(tmp_path)
    old = tmp_path / 'old-reviewed.json'
    review.save(old)
    old_bytes = old.read_bytes()
    def interact(wx):
        wx.texts[3].ChangeValue('Unsaved text')
        wx.buttons[6].click()
        assert wx.texts[-1].value == (
            'Операцію з голосовим корпусом не завершено: Виберіть новий шлях для перевіреної копії.'
            if language == 'uk' else
            'Voice corpus operation not completed: Choose a new path for the reviewed copy.')
        assert wx.texts[-1].focused and not review.dirty
        assert review.row(0)['text'] == row['text']
        assert old.read_bytes() == old_bytes and review.output == old
    wx = review_wx(monkeypatch, interact, path=old)
    ui.show_voice_corpus_review(studio(language), review)
    assert wx.file_dialogs[0].destroyed and review.source.read_bytes() == original



@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('existing_copy', [False, True])
def test_corpus_save_collision_is_localized_and_never_overwrites(monkeypatch, tmp_path, language, existing_copy):
    review, row, original = real_review(tmp_path)
    old = tmp_path / 'old-reviewed.json'
    if existing_copy:
        review.save(old)
        old_bytes = old.read_bytes()
    target = tmp_path / 'occupied.json'
    target.write_bytes(b'Independent file must not be overwritten.')
    occupied = target.read_bytes()
    recovered = tmp_path / 'recovered.json'
    changed = 'My unsaved edit & Україна'
    def interact(wx):
        wx.texts[3].ChangeValue(changed)
        wx.buttons[6 if existing_copy else 5].click()
        status = wx.texts[-1]
        assert status.focused and status.value == (
            'Операцію з голосовим корпусом не завершено: За вибраним шляхом уже існує файл. Виберіть новий файл.'
            if language == 'uk' else
            'Voice corpus operation not completed: A reviewed copy already exists at the selected path. Choose a new file.')
        assert review.dirty and review.row(0)['text'] == changed
        assert target.read_bytes() == occupied
        assert review.output == (old if existing_copy else None)
        picker = wx.FileDialog
        def choose_recovery(*args, **kwargs):
            result = picker(*args, **kwargs)
            result.GetPath = lambda: str(recovered)
            return result
        wx.FileDialog = choose_recovery
        wx.buttons[6].click()
        assert review.output == recovered and not review.dirty
        assert status.focused and str(recovered) in status.value
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact, path=target)
    ui.show_voice_corpus_review(studio(language), review)
    assert json.loads(recovered.read_text(encoding='utf-8'))[0]['text'] == changed
    assert target.read_bytes() == occupied and review.source.read_bytes() == original
    if existing_copy:
        assert old.read_bytes() == old_bytes
    assert all(p.destroyed for p in wx.file_dialogs)
    assert wx.dialog.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corpus_missing_saved_copy_recovers_through_save_as(monkeypatch, tmp_path, language):
    review, row, original = real_review(tmp_path)
    old = tmp_path / 'old-reviewed.json'
    review.save(old)
    old.unlink()
    recovered = tmp_path / 'recovered.json'
    changed = 'Recover this text & Україна'
    def interact(wx):
        wx.texts[3].ChangeValue(changed)
        wx.buttons[5].click()
        status = wx.texts[-1]
        assert status.focused and status.value == (
            'Операцію з голосовим корпусом не завершено: Перевірену копію не знайдено. Збережіть її в новий файл.'
            if language == 'uk' else
            'Voice corpus operation not completed: The reviewed copy is missing. Save to a new file.')
        assert review.output == old and review.dirty
        assert review.row(0)['text'] == changed and not old.exists()
        wx.buttons[6].click()
        assert review.output == recovered and not review.dirty
        assert status.focused and str(recovered) in status.value
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact, path=recovered)
    ui.show_voice_corpus_review(studio(language), review)
    assert json.loads(recovered.read_text(encoding='utf-8'))[0]['text'] == changed
    assert not old.exists() and review.source.read_bytes() == original
    assert wx.dialog.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('route', ['save', 'find_pending'])
def test_corpus_exclusion_refreshes_state_and_clears_approval_controls(monkeypatch, tmp_path, language, route):
    review, row, original = real_review(tmp_path)
    target = tmp_path / 'Reviewed.json'
    pending = 'очікує перевірки' if language == 'uk' else 'pending'
    excluded = 'виключено' if language == 'uk' else 'excluded'
    def interact(wx):
        assert wx.texts[0].value.endswith('; ' + pending)
        for control in wx.checks:
            control.SetValue(True)
        wx.buttons[5 if route == 'save' else 2].click()
        assert review.row(0)['review_status'] == 'excluded'
        assert wx.texts[0].value.endswith('; ' + excluded)
        assert [control.GetValue() for control in wx.checks] == [False, False, False, True]
        assert wx.texts[-1].focused
        if route == 'save':
            assert json.loads(target.read_text(encoding='utf-8'))[0]['review_status'] == 'excluded'
        # Reinclude without a new approval: the previously cleared flags must not revive.
        wx.checks[-1].SetValue(False)
        wx.buttons[5].click()
        saved = json.loads(target.read_text(encoding='utf-8'))[0]
        assert saved['review_status'] == 'pending'
        assert not any(saved[key] for key in ('speaker_verified', 'text_verified', 'clean_verified'))
        assert wx.texts[0].value.endswith('; ' + pending)
        assert wx.texts[1].value == row['speaker'] and wx.texts[3].value == row['text']
        assert not review.dirty
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact, path=target)
    ui.show_voice_corpus_review(studio(language), review)
    assert review.source.read_bytes() == original and not wx.prompts


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('valid_audio', [True, False])
def test_corpus_approval_state_changes_only_after_validation(monkeypatch, tmp_path, language, valid_audio):
    import wave
    review, row, original = real_review(tmp_path)
    target = tmp_path / 'Reviewed.json'
    if valid_audio:
        with wave.open(row['audio_path'], 'wb') as stream:
            stream.setparams((1, 2, 16000, 16000, 'NONE', 'not compressed'))
            stream.writeframes(b'\x01\x00' * 16000)
    pending = 'очікує перевірки' if language == 'uk' else 'pending'
    approved = 'затверджено' if language == 'uk' else 'approved'
    def interact(wx):
        for control in wx.checks[:3]:
            control.SetValue(True)
        wx.buttons[5].click()
        assert wx.texts[-1].focused
        assert [control.GetValue() for control in wx.checks] == [True, True, True, False]
        if valid_audio:
            saved = json.loads(target.read_text(encoding='utf-8'))[0]
            assert saved['review_status'] == 'approved'
            assert len(saved['approved_audio_sha256']) == 64
            assert wx.texts[0].value.endswith('; ' + approved)
            assert not review.dirty
            wx.buttons[-1].click()
        else:
            assert not target.exists() and review.row(0) == row
            assert wx.texts[0].value.endswith('; ' + pending)
    wx = review_wx(monkeypatch, interact, path=target)
    ui.show_voice_corpus_review(studio(language), review)
    assert review.source.read_bytes() == original
    assert wx.file_dialogs[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize(('entered', 'canonical'), [(' EN_US ', 'en-us'), (' UK ', 'uk'), ('', 'und'), (' PT_BR ', 'pt-br')])
@pytest.mark.parametrize('route', ['save', 'find_pending'])
def test_corpus_normalized_fields_match_committed_model(monkeypatch, tmp_path, language, entered, canonical, route):
    review, row, original = real_review(tmp_path)
    target = tmp_path / 'Reviewed.json'
    review.save(target)
    changed = '  Exact {literal} & Україна\r\nNext line.  '
    def interact(wx):
        wx.texts[1].ChangeValue('  Мовець {literal}  ')
        wx.texts[2].ChangeValue(entered)
        wx.texts[3].ChangeValue(changed)
        wx.buttons[5 if route == 'save' else 2].click()
        saved_row = review.row(0)
        assert saved_row['speaker'] == 'Мовець {literal}'
        assert saved_row['language_id'] == canonical
        assert wx.texts[1].GetValue() == saved_row['speaker']
        assert wx.texts[2].GetValue() == saved_row['language_id']
        assert wx.texts[3].GetValue() == saved_row['text'] == changed
        assert wx.texts[-1].focused
        if route == 'find_pending':
            assert review.dirty
            wx.buttons[5].click()
        assert not review.dirty
        assert json.loads(target.read_text(encoding='utf-8'))[0] == review.row(0)
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(studio(language), review)
    assert review.source.read_bytes() == original and not wx.prompts
    assert wx.dialog.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corpus_invalid_language_retains_uncommitted_inputs(monkeypatch, tmp_path, language):
    review, row, original = real_review(tmp_path)
    target = tmp_path / 'Reviewed.json'
    review.save(target)
    prior = target.read_bytes()
    def interact(wx):
        wx.texts[1].ChangeValue('  Pending {user}  ')
        wx.texts[2].ChangeValue('not a language tag')
        wx.buttons[5].click()
        assert wx.texts[1].GetValue() == '  Pending {user}  '
        assert wx.texts[2].GetValue() == 'not a language tag'
        assert wx.texts[-1].focused
        assert review.row(0) == row and target.read_bytes() == prior and not review.dirty
    review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(studio(language), review)
    assert review.source.read_bytes() == original


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('raw, ukrainian', [
    ('The approved WAV changed. Clear an approval, then review the current recording.',
     'Затверджений WAV змінився. Скиньте підтвердження, а потім перевірте поточний запис.'),
    ('The reviewed corpus exceeds the JSON budget.',
     'Перевірений корпус перевищує допустимий розмір JSON.'),
    ('Choose a new destination for the VoiceWorkshop output.',
     'Виберіть нове місце для результатів VoiceWorkshop.'),
    ('Voice corpus export cancelled.', 'Експорт голосового корпусу скасовано.'),
    ('Choose two different voice recordings for comparison.',
     'Виберіть два різні голосові записи для порівняння.'),
    ('Private {literal} & Україна', 'Private {literal} & Україна'),
])
def test_corpus_worker_known_diagnostics_localize_without_rewriting_external_text(language, raw, ukrainian):
    view = studio(language)
    t = dialog_translator(view.dialog, ui._UK)
    error = ValueError(raw)
    ui._report_error(view, error, t)
    prefix = ('Операцію з голосовим корпусом не завершено: ' if language == 'uk'
              else 'Voice corpus operation not completed: ')
    view._message.assert_called_once_with(prefix + (ukrainian if language == 'uk' else raw), focus=True)
    assert str(error) == raw


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corpus_dialog_destroyed_even_if_unregister_fails(monkeypatch, tmp_path, language):
    review, row, _ = real_review(tmp_path)
    Path(row['audio_path']).write_bytes(b'synthetic; player is a double')
    playback, request = Mock(), Mock()
    monkeypatch.setattr(player, 'WavePlayer', Mock(return_value=playback))
    unregister = Mock(side_effect=RuntimeError('synthetic unregister failure'))
    callbacks = {}
    def media_action(action, **kwargs):
        callbacks.update(kwargs)
        action()
        return request
    view = studio(language)
    view.operation_progress = SimpleNamespace(register_player=Mock(return_value=unregister),
                                             media_action=media_action)
    def interact(wx):
        wx.buttons[3].click()
        wx.buttons[-1].click()
    wx = review_wx(monkeypatch, interact)
    with pytest.raises(RuntimeError, match='synthetic unregister failure'):
        ui.show_voice_corpus_review(view, review)
    playback.close.assert_called_once()
    request.close.assert_called_once()
    unregister.assert_called_once()
    assert not callbacks['alive']()
    assert wx.dialog.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('raw, uk', [
    ('The selected WAV is outside the selected directory.', 'Вибраний WAV розташований поза вибраною папкою.'),
    ('Stop the microphone recording and confirm cleanup before starting playback.',
     'Зупиніть запис із мікрофона та підтвердьте звільнення ресурсів перед початком відтворення.'),
    ('Progress audio has not released its device. Playback was not started.',
     'Звукові повідомлення про перебіг не звільнили пристрій. Відтворення не розпочато.'),
])
def test_corpus_playback_known_error_localizes_in_failure_callback(monkeypatch, tmp_path, language, raw, uk):
    review, row, _ = real_review(tmp_path)
    Path(row['audio_path']).write_bytes(b'synthetic; player is a double')
    playback, request = Mock(), Mock()
    monkeypatch.setattr(player, 'WavePlayer', Mock(return_value=playback))
    def media_action(action, **kwargs):
        kwargs['failed'](ValueError(raw))
        return request
    view = studio(language)
    view.operation_progress = SimpleNamespace(register_player=Mock(return_value=Mock()),
                                             media_action=media_action)
    def interact(wx):
        wx.buttons[3].click()
        expected = ('Не вдалося відтворити зразок. ' + uk
                    if language == 'uk' else 'Could not play the candidate. ' + raw)
        assert wx.texts[-1].value == expected
        wx.buttons[-1].click()
    review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(view, review)
    request.close.assert_called_once()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corpus_stop_known_error_localizes_without_claiming_success(monkeypatch, tmp_path, language):
    review, row, _ = real_review(tmp_path)
    Path(row['audio_path']).write_bytes(b'synthetic; player is a double')
    playback = Mock()
    raw = 'The selected WAV is outside the selected directory.'
    playback.status.return_value = SimpleNamespace(state='error', error=raw)
    monkeypatch.setattr(player, 'WavePlayer', Mock(return_value=playback))
    view = studio(language)
    def interact(wx):
        wx.buttons[3].click()
        wx.buttons[4].click()
        expected = ('Зупинку відтворення не підтверджено. Вибраний WAV розташований поза вибраною папкою.'
                    if language == 'uk' else 'Playback stop was not confirmed. ' + raw)
        assert wx.texts[-1].value == expected
        wx.buttons[-1].click()
    review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(view, review)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('nested', ['save', 'save_as', 'find_pending', 'close'])
def test_corpus_nested_parent_commands_do_not_commit_cancelled_picker(monkeypatch, tmp_path, language, nested):
    review, row, original = real_review(tmp_path)
    old, new = tmp_path / 'old.json', tmp_path / 'new.json'
    review.save(old)
    old_bytes = old.read_bytes()
    changed = 'Pending edit & Україна {literal}'

    def interact(wx):
        original_picker = wx.FileDialog
        def create(*args, **kwargs):
            picker = original_picker(*args, **kwargs)
            if len(wx.file_dialogs) == 1:
                def modal():
                    wx.buttons[{'save': 5, 'save_as': 6, 'find_pending': 2, 'close': 7}[nested]].click()
                    return wx.ID_CANCEL
                picker.ShowModal = modal
            return picker
        wx.FileDialog = create
        wx.texts[3].ChangeValue(changed)
        wx.buttons[6].click()
        assert len(wx.file_dialogs) == 1 and wx.file_dialogs[0].destroyed
        assert not wx.prompts and not wx.dialog.ended
        assert old.read_bytes() == old_bytes and not new.exists()
        assert review.row(0) == row and not review.dirty
        assert wx.texts[3].GetValue() == changed
        # The next explicit command, after cancellation, is allowed.
        wx.buttons[5].click()
        assert json.loads(old.read_text(encoding='utf-8'))[0]['text'] == changed
        assert not review.dirty
        wx.buttons[-1].click()
        assert wx.dialog.ended == [wx.ID_CLOSE]

    wx = review_wx(monkeypatch, interact, path=new, file_result=5, message_result=3)
    ui.show_voice_corpus_review(studio(language), review)
    assert review.source.read_bytes() == original and wx.dialog.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corpus_nested_save_cannot_bypass_cancelled_close_confirmation(monkeypatch, tmp_path, language):
    review, row, original = real_review(tmp_path)
    old = tmp_path / 'old.json'
    review.save(old)
    old_bytes = old.read_bytes()
    changed = 'Edit preserved while choosing Cancel'

    def interact(wx):
        original_prompt = wx.MessageDialog
        def create(*args, **kwargs):
            prompt = original_prompt(*args, **kwargs)
            def modal():
                save_id, = [identity for flags, key, identity in wx.dialog.accelerators
                            if flags == wx.ACCEL_CTRL and key == ord('S')]
                wx.dialog.bindings[('menu', save_id)](None)
                return wx.ID_CANCEL
            prompt.ShowModal = modal
            return prompt
        wx.MessageDialog = create
        wx.texts[3].ChangeValue(changed)
        wx.buttons[-1].click()
        assert len(wx.prompts) == 1 and wx.prompts[0].destroyed
        assert not wx.dialog.ended and old.read_bytes() == old_bytes
        assert review.row(0) == row and not review.dirty
        assert wx.texts[3].GetValue() == changed
        wx.buttons[5].click()
        assert json.loads(old.read_text(encoding='utf-8'))[0]['text'] == changed
        wx.buttons[-1].click()
        assert wx.dialog.ended == [wx.ID_CLOSE]

    wx = review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(studio(language), review)
    assert review.source.read_bytes() == original and wx.dialog.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('phase', ['ended', 'destroyed'])
def test_corpus_late_parent_command_cannot_write_after_close(monkeypatch, tmp_path, language, phase):
    review, row, original = real_review(tmp_path)
    old = tmp_path / 'old.json'
    review.save(old)
    old_bytes = old.read_bytes()

    def stale(wx):
        wx.texts[3].ChangeValue('Stale native callback must not commit')
        wx.buttons[5].click()
        assert old.read_bytes() == old_bytes and review.row(0) == row
        assert not review.dirty and wx.dialog.ended == [wx.ID_CLOSE]

    def interact(wx):
        wx.buttons[-1].click()
        assert wx.dialog.ended == [wx.ID_CLOSE]
        if phase == 'ended':
            stale(wx)

    wx = review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(studio(language), review)
    if phase == 'destroyed':
        stale(wx)
    assert review.source.read_bytes() == original and wx.dialog.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('failure_count', [1, 2, 3])
def test_corpus_player_registration_failure_never_admits_untracked_playback(
        monkeypatch, tmp_path, language, failure_count):
    review, row, original = real_review(tmp_path)
    source = Path(row['audio_path'])
    source.write_bytes(b'synthetic; explicit player double')
    playback, remove = Mock(), Mock()
    factory = Mock(return_value=playback)
    monkeypatch.setattr(player, 'WavePlayer', factory)
    failure = RuntimeError('Registration failed {exact diagnostic} & Україна')
    register = Mock(side_effect=[failure] * failure_count + [remove])
    requests = []

    def media_action(action, **kwargs):
        assert kwargs['alive']()
        action()
        request = Mock()
        requests.append(request)
        return request

    handoff = Mock(side_effect=media_action)
    view = studio(language)
    view.operation_progress = SimpleNamespace(register_player=register, media_action=handoff)
    prefix = ('Операцію з голосовим корпусом не завершено: ' if language == 'uk'
              else 'Voice corpus operation not completed: ')

    def interact(wx):
        for _ in range(failure_count):
            wx.buttons[3].click()
            assert wx.texts[-1].GetValue() == prefix + str(failure)
            assert wx.texts[-1].focused
            playback.play.assert_not_called()
            handoff.assert_not_called()
        wx.buttons[3].click()
        wx.buttons[3].click()
        assert register.call_count == failure_count + 1
        assert playback.play.call_count == 2
        playback.play.assert_called_with(source)
        assert handoff.call_count == 2
        wx.buttons[-1].click()

    wx = review_wx(monkeypatch, interact)
    ui.show_voice_corpus_review(view, review)
    factory.assert_called_once()
    playback.close.assert_called_once()
    remove.assert_called_once()
    assert all(request.close.call_count == 1 for request in requests)
    assert review.source.read_bytes() == original and wx.dialog.destroyed
