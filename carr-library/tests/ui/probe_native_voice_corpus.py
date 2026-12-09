"""Actual Windows native corpus review, independent providers, simulated OS keys.
Controlled audio admission only: no microphone, content playback, physical keyboard,
NVDA speech (unless an owned observer is supplied), or installed build.
"""
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch
import wave

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe_literature_matrix_providers import observe

NAMES = {
    'en': (
        'Voice corpus review', 'Candidate number, session and review state',
        'Reviewed speaker label', 'Transcript language code, for example uk or en',
        'Verbatim words', 'Voice corpus review status',
        'Speaker and permission to use this recording confirmed', 'Transcript is verbatim',
        'Clean single-speaker recording', 'Exclude this candidate from training',
        'Previous candidate', 'Next candidate', 'Find next pending', 'Listen to candidate',
        'Stop playback', 'Save reviewed copy (Ctrl+S)', 'Save reviewed copy as (Ctrl+Shift+S)', 'Close'),
    'uk': (
        'Перевірка голосового корпусу', 'Номер зразка, сесія та стан перевірки',
        'Перевірена мітка мовця', 'Код мови транскрипту, наприклад uk або en',
        'Дослівний текст', 'Стан перевірки голосового корпусу',
        'Мовця та дозвіл на використання цього запису підтверджено', 'Транскрипт дослівний',
        'Чистий запис одного мовця', 'Не використовувати цей зразок для навчання',
        'Попередній зразок', 'Наступний зразок', 'Знайти наступний неперевірений зразок',
        'Прослухати зразок', 'Зупинити відтворення',
        'Зберегти перевірену копію (Ctrl+S)', 'Зберегти перевірену копію як (Ctrl+Shift+S)', 'Закрити'),
}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_corpus_review_provider_and_keys(tmp_path, language, speech_observer=None):
    assert sys.platform == 'win32', 'Actual Windows is required'
    import wx
    from carr_library.audio.voiceworkshop_review import VoiceWorkshopReview
    from carr_library.audio.player import WavePlayer
    from carr_library.ui.operation_progress import OperationProgress
    from carr_library.ui import voice_corpus_dialog as ui

    assert Path(ui.__file__).resolve().is_relative_to(Path.cwd().resolve() / 'src')
    app = wx.GetApp() or wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    frame = wx.Frame(None, title='Synthetic corpus review host', size=(900, 750))
    frame.ui_language = language
    frame.Show()
    frame.Raise()
    app.Yield()
    simulator = wx.UIActionSimulator()
    audio = tmp_path / 'Audio'
    audio.mkdir()
    original = tmp_path / 'Candidate.json'
    target = tmp_path / 'Reviewed.json'
    row = dict(id='sample-1', session='session {literal}', speaker='Speaker {user}',
               language_id='en-us', text='Verbatim {literal} & Україна',
               review_status='pending', audio_path=str(audio / 'Original.wav'),
               speaker_verified=False, text_verified=False, clean_verified=False)
    original.write_text(json.dumps([row], ensure_ascii=False), encoding='utf-8')
    raw = original.read_bytes()
    review = VoiceWorkshopReview(original, audio)
    review.save(target)
    # Synthetic local WAV is never allowed to start playback in this probe.
    # The real presenter, real wx event queue and real WavePlayer stop/close
    # are used; only the notification endpoint's readiness is controlled.
    clip = audio / 'Original.wav'
    with wave.open(str(clip), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\x00\x00' * 1600)
    original_audio = clip.read_bytes()
    progress_root = tmp_path / 'progress-library'
    progress_root.mkdir()
    frame.library = SimpleNamespace(root=progress_root)
    frame_messages = []
    frame.report = frame_messages.append

    class ControlledNotificationEndpoint:
        def __init__(self):
            self.quiescent = True
            self.closed = False

        def configure(self, preferences):
            self.preferences = preferences

        def environment(self, **values):
            self.environment_values = values

        def close(self):
            self.closed = True

    endpoint = ControlledNotificationEndpoint()
    clock = [0.0]
    presenter = OperationProgress(frame, wx.Gauge(frame), wx.StaticText(frame),
                                  wx_module=wx, notifications=endpoint,
                                  clock=lambda: clock[0], start_timer=False)
    studio = SimpleNamespace(dialog=frame, operation_progress=presenter)
    play_guard = None
    names = NAMES[language]
    errors, checks, records = [], [], []

    def check(name, condition):
        assert condition, name
        checks.append(name)

    def pump(predicate, seconds=4):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            app.Yield()
            if predicate():
                return True
            wx.MilliSleep(15)
        return bool(predicate())

    def modal():
        return next((w for w in wx.GetTopLevelWindows()
                     if isinstance(w, wx.Dialog) and w.GetTitle() == names[0]
                     and w.IsModal() and w.IsShown()), None)

    def abort():
        errors.append('native modal watchdog')
        d = modal()
        if d:
            d.EndModal(wx.ID_CANCEL)

    changed = 'Changed {literal} & Україна'

    recovered_text = 'Recovered {literal} & Україна'

    def mark():
        return speech_observer.mark() if speech_observer is not None else None

    def action_focus(control, description):
        before = mark()
        control.SetFocus()
        check(description, pump(lambda: wx.Window.FindFocus() == control))
        if speech_observer is not None:
            speech_observer.await_focus(before, int(control.GetHandle()), control.GetName(), pump)
            check(description + ' remains current after NVDA focus',
                  wx.Window.FindFocus() == control)
        return before

    def spoken(marker, control, phrases):
        if speech_observer is not None:
            speech_observer.require(marker, int(control.GetHandle()), control.GetName(), phrases, pump)
            checks.append('fresh actual NVDA speech: ' + control.GetName())

    def inspect():
        dialog = modal()
        try:
            check('real modal dialog is visible', dialog is not None)
            children = dialog.GetChildren()
            controls = {w.GetName(): w for w in children
                        if isinstance(w, (wx.TextCtrl, wx.CheckBox, wx.Button))}
            check('all 17 actual controls have exact locale names',
                  len(controls) == 17 and set(controls) == set(names[1:]))
            position, speaker, lang, transcript, status = (controls[name] for name in names[1:6])
            check('user input stays literal', speaker.GetValue() == row['speaker']
                  and lang.GetValue() == row['language_id'] and transcript.GetValue() == row['text'])
            check('all consent flags remain unchecked', all(not controls[n].GetValue() for n in names[6:10]))
            check('read-only fields are multiline', all(not w.IsEditable() and w.IsMultiLine()
                  for w in (position, status)))
            check('initial native focus is the candidate position', pump(lambda: wx.Window.FindFocus() == position))
            # Inspect both independent Windows provider layers, not wx names alone.
            targets = []
            for name in names[1:]:
                w = controls[name]
                role = ((50004, 42) if isinstance(w, wx.TextCtrl) else
                        (50002, 44) if isinstance(w, wx.CheckBox) else (50000, 43))
                item = dict(control=name, hwnd=int(w.GetHandle()), expected_names=[name],
                            expected_uia_role=role[0], expected_msaa_role=role[1],
                            wx_enabled=bool(w.IsEnabled()))
                if w in (position, transcript):
                    item.update(value_pattern='multiline', expected_value=w.GetValue())
                targets.append(item)
            rows = observe(app, targets, 25)
            assert not errors, errors
            records.extend(rows)
            check('each requested handle received a result', len(rows) == len(targets))
            for expected, observed in zip(targets, rows, strict=True):
                check('provider handle is exact: ' + expected['control'],
                      expected['hwnd'] == observed['hwnd'])
                for provider in ('uia', 'msaa'):
                    p = observed[provider]
                    check(provider + ' exact name and role: ' + expected['control'],
                          p.get('result') == 'OBSERVED' and p.get('name') in expected['expected_names']
                          and p.get('role') == expected['expected_' + provider + '_role'])
                    if 'expected_value' in expected:
                        value = p.get('value_observation', {})
                        check(provider + ' complete literal value: ' + expected['control'],
                              value.get('result') == 'OBSERVED' and value.get('complete') is True
                              and value.get('value', '').replace('\r\n', '\n') == expected['expected_value'])
            dialog.Raise()
            position.SetFocus()
            check('position has actual native focus before Tab', pump(lambda: wx.Window.FindFocus() == position))
            check('native Tab injected', simulator.Char(wx.WXK_TAB))
            check('Tab reaches speaker input', pump(lambda: wx.Window.FindFocus() == speaker))
            check('native Shift+Tab injected', simulator.Char(wx.WXK_TAB, wx.MOD_SHIFT))
            check('Shift+Tab returns to position', pump(lambda: wx.Window.FindFocus() == position))
            # No audio device is needed for Stop before any Listen request.
            # Use real OS button activation and inspect both native providers.
            stop_button = controls[names[14]]
            action_focus(stop_button, 'Stop button receives native focus')
            stop_mark = mark()
            check('native Space on Stop injected', simulator.Char(wx.WXK_SPACE))
            expected_stop = ('Відтворення ще не запитувалося.' if language == 'uk'
                             else 'No playback has been requested.')
            check('Stop before Listen focuses exact localized status',
                  pump(lambda: status.GetValue() == expected_stop and wx.Window.FindFocus() == status))
            spoken(stop_mark, status, [expected_stop.rstrip('.')])
            stop_target = dict(control=names[5], hwnd=int(status.GetHandle()), value_pattern='multiline',
                               expected_value=expected_stop)
            stop_rows = observe(app, [stop_target], 10)
            assert not errors, errors
            records.extend(stop_rows)
            check('Stop status provider handle is exact', len(stop_rows) == 1
                  and stop_rows[0]['hwnd'] == stop_target['hwnd'])
            for provider in ('uia', 'msaa'):
                value = stop_rows[0][provider].get('value_observation', {})
                check(provider + ' complete localized Stop status',
                      value.get('result') == 'OBSERVED' and value.get('complete') is True
                      and value.get('value', '').replace('\r\n', '\n') == expected_stop)
            # Actual keyboard-driven admission through the integrated presenter,
            # first with a controlled recording reservation, then with an
            # unavailable notification endpoint. No microphone is opened.
            listen_button = controls[names[13]]

            def verify_media_status(marker, expected, phrases, description):
                check(description + ' exact value and focus',
                      pump(lambda: status.GetValue() == expected and wx.Window.FindFocus() == status))
                spoken(marker, status, phrases)
                target = dict(control=names[5], hwnd=int(status.GetHandle()),
                              value_pattern='multiline', expected_value=expected)
                observed = observe(app, [target], 10)
                records.extend(observed)
                check(description + ' exact provider handle',
                      len(observed) == 1 and observed[0]['hwnd'] == target['hwnd'])
                for provider in ('uia', 'msaa'):
                    value = observed[0][provider].get('value_observation', {})
                    check(description + ' ' + provider + ' exact value',
                          value.get('result') == 'OBSERVED' and value.get('complete') is True
                          and value.get('value', '').replace('\r\n', '\n') == expected)
                check(description + ' content playback was never admitted',
                      play_guard.call_count == 0)

            reservation = presenter.hold_audio(recording=True)
            try:
                action_focus(listen_button, 'Listen focused with controlled recording reservation')
                refusal_mark = mark()
                check('native Space on Listen during recording reservation',
                      simulator.Char(wx.WXK_SPACE))
                refused = ('Не вдалося відтворити зразок. Зупиніть запис із мікрофона та підтвердьте звільнення ресурсів перед початком відтворення.'
                           if language == 'uk' else
                           'Could not play the candidate. Stop the microphone recording and confirm cleanup before starting playback.')
                verify_media_status(refusal_mark, refused,
                    ['Зупиніть запис із мікрофона', 'перед початком відтворення'] if language == 'uk'
                    else ['Stop the microphone recording', 'before starting playback'],
                    'recording reservation refusal')
                check('reservation remains owned; no pending content request',
                      presenter._recording_holds == {reservation.token}
                      and presenter._holds == {reservation.token} and not presenter._requests)
            finally:
                reservation.close()
            check('recording reservation released', not presenter._recording_holds and not presenter._holds)

            def queue_while_busy():
                endpoint.quiescent = False
                action_focus(listen_button, 'Listen focused with controlled busy notification endpoint')
                check('native Space on Listen while endpoint busy', simulator.Char(wx.WXK_SPACE))
                check('actual presenter owns one deferred request',
                      pump(lambda: len(presenter._requests) == 1 and len(presenter._holds) == 1))
                pending = next(iter(presenter._requests))
                check('native request has live timer and no content playback',
                      not pending.closed and pending.timer is not None and play_guard.call_count == 0)
                return pending

            pending = queue_while_busy()
            action_focus(stop_button, 'Stop focused during pending request')
            pending_stop_mark = mark()
            check('native Space on Stop while request pending', simulator.Char(wx.WXK_SPACE))
            stopped = 'Відтворення зупинено.' if language == 'uk' else 'Playback stopped.'
            verify_media_status(pending_stop_mark, stopped, [stopped.rstrip('.')], 'pending request Stop')
            check('Stop closes request and releases timer and hold',
                  pending.closed and pending.timer is None and not presenter._requests and not presenter._holds)
            endpoint.quiescent = True
            clock[0] = pending.deadline + 1
            wx.MilliSleep(60)
            app.Yield()
            check('late endpoint readiness after Stop cannot start content',
                  play_guard.call_count == 0 and status.GetValue() == stopped)

            pending = queue_while_busy()
            timeout_mark = mark()
            clock[0] = pending.deadline + 1
            timed_out = ('Не вдалося відтворити зразок. Звукові повідомлення про перебіг не звільнили пристрій. Відтворення не розпочато.'
                         if language == 'uk' else
                         'Could not play the candidate. Progress audio has not released its device. Playback was not started.')
            verify_media_status(timeout_mark, timed_out,
                ['Звукові повідомлення про перебіг не звільнили пристрій', 'Відтворення не розпочато']
                if language == 'uk' else ['Progress audio has not released its device', 'Playback was not started'],
                'busy notification timeout')
            check('timeout releases actual request, timer and hold',
                  pending.closed and pending.timer is None and not presenter._requests and not presenter._holds)
            endpoint.quiescent = True
            wx.MilliSleep(60)
            app.Yield()
            check('late endpoint readiness after timeout cannot start content',
                  play_guard.call_count == 0 and status.GetValue() == timed_out)
            # Only the transcript fixture is injected programmatically; save and close use OS keys.
            transcript.ChangeValue(changed)
            canonical_speaker = 'Speaker {user} & Україна'
            speaker.ChangeValue('  ' + canonical_speaker + '  ')
            lang.ChangeValue(' UK_UA ')
            action_focus(transcript, 'transcript focused before save')
            save_mark = mark()
            check('native Ctrl+S injected', simulator.Char(ord('S'), wx.MOD_CONTROL))
            check('Ctrl+S saved the actual reviewed copy and focused status',
                  pump(lambda: json.loads(target.read_text(encoding='utf-8'))[0]['text'] == changed
                       and wx.Window.FindFocus() == status))
            spoken(save_mark, status, ['Перевірену копію збережено' if language == 'uk' else 'Reviewed copy saved'])
            check('canonical speaker and language reflected after OS save',
                  speaker.GetValue() == canonical_speaker and lang.GetValue() == 'uk-ua'
                  and review.row(0)['speaker'] == canonical_speaker
                  and review.row(0)['language_id'] == 'uk-ua')
            canonical_targets = [
                dict(control=w.GetName(), hwnd=int(w.GetHandle()), value_pattern='value',
                     expected_value=expected)
                for w, expected in ((speaker, canonical_speaker), (lang, 'uk-ua'))]
            canonical_rows = observe(app, canonical_targets, 10)
            records.extend(canonical_rows)
            check('exact canonical field provider handles',
                  [r['hwnd'] for r in canonical_rows] == [r['hwnd'] for r in canonical_targets])
            for observed, expected in zip(canonical_rows, canonical_targets, strict=True):
                for provider in ('uia', 'msaa'):
                    value = observed[provider].get('value_observation', {})
                    check(provider + ' exact canonical value: ' + expected['control'],
                          value.get('result') == 'OBSERVED' and value.get('complete') is True
                          and value.get('value') == expected['expected_value'])
            check('canonical observation did not steal saved status focus',
                  wx.Window.FindFocus() == status)
            saved_target = dict(control=names[5], hwnd=int(status.GetHandle()), value_pattern='multiline',
                                expected_value=status.GetValue())
            saved_rows = observe(app, [saved_target], 10)
            assert not errors, errors
            records.extend(saved_rows)
            check('exact saved-copy status contains output path', str(target) in status.GetValue())
            for provider in ('uia', 'msaa'):
                value = saved_rows[0][provider].get('value_observation', {})
                check(provider + ' complete saved-copy status',
                      value.get('result') == 'OBSERVED' and value.get('complete') is True
                      and value.get('value', '').replace('\r\n', '\n') == status.GetValue())
            # Exercise the canonical review state through OS keys after a real save.
            flag_controls = [controls[n] for n in names[6:10]]
            def toggle(control, expected):
                dialog.Raise()
                control.SetFocus()
                check('flag native focus: ' + control.GetName(),
                      pump(lambda: wx.Window.FindFocus() == control))
                check('native Space on flag: ' + control.GetName(), simulator.Char(wx.WXK_SPACE))
                check('flag state after native Space: ' + control.GetName(),
                      pump(lambda: control.GetValue() == expected))

            def check_review_state(state, caption, expected_flags):
                check('canonical model state: ' + state, review.row(0)['review_status'] == state)
                check('localized position state: ' + state, position.GetValue().endswith('; ' + caption))
                check('native consent flags: ' + state,
                      [w.GetValue() for w in flag_controls] == expected_flags)
                check('saved copy state: ' + state,
                      json.loads(target.read_text(encoding='utf-8'))[0]['review_status'] == state)
                check('save status retains native focus: ' + state, wx.Window.FindFocus() == status)
                targets = [dict(control=names[1], hwnd=int(position.GetHandle()),
                                value_pattern='multiline', expected_value=position.GetValue())]
                targets += [dict(control=w.GetName(), hwnd=int(w.GetHandle())) for w in flag_controls]
                observed = observe(app, targets, 15)
                records.extend(observed)
                check('provider handles: ' + state,
                      [r['hwnd'] for r in observed] == [r['hwnd'] for r in targets])
                for provider in ('uia', 'msaa'):
                    value = observed[0][provider].get('value_observation', {})
                    check(provider + ' complete canonical position: ' + state,
                          value.get('result') == 'OBSERVED' and value.get('complete') is True
                          and value.get('value', '').replace('\r\n', '\n') == position.GetValue())
                for w, item, expected in zip(flag_controls, observed[1:], expected_flags, strict=True):
                    provider = item['msaa']
                    check('MSAA checked bit: ' + state + ' ' + w.GetName(),
                          provider.get('result') == 'OBSERVED' and provider.get('name') == w.GetName()
                          and bool(int(provider['state']) & 16) == expected)

                if speech_observer is not None:
                    state_mark = action_focus(position, 'fresh NVDA position focus: ' + state)
                    spoken(state_mark, position, [caption])

            for flag in flag_controls:
                toggle(flag, True)
            check('native Ctrl+S excludes', simulator.Char(ord('S'), wx.MOD_CONTROL))
            check('exclusion committed', pump(lambda: review.row(0)['review_status'] == 'excluded'
                  and wx.Window.FindFocus() == status))
            check_review_state('excluded', 'виключено' if language == 'uk' else 'excluded',
                               [False, False, False, True])
            toggle(flag_controls[-1], False)
            check('native Ctrl+S reincludes', simulator.Char(ord('S'), wx.MOD_CONTROL))
            check('reinclusion committed', pump(lambda: review.row(0)['review_status'] == 'pending'
                  and wx.Window.FindFocus() == status))
            check_review_state('pending', 'очікує перевірки' if language == 'uk' else 'pending',
                               [False, False, False, False])
            check('no silent approval revival', not any(review.row(0)[key]
                  for key in ('speaker_verified', 'text_verified', 'clean_verified')))
            # Real filesystem deletion, native Ctrl+S and exact status through both providers.
            # Restore the identical previous bytes externally, then retry. Save As is a separate route.
            saved_bytes = target.read_bytes()
            target.unlink()
            transcript.ChangeValue(recovered_text)
            action_focus(transcript, 'transcript focused before missing-copy save')
            missing_mark = mark()
            check('native Ctrl+S on missing copy injected', simulator.Char(ord('S'), wx.MOD_CONTROL))
            missing = ('Операцію з голосовим корпусом не завершено: Перевірену копію не знайдено. Збережіть її в новий файл.'
                       if language == 'uk' else
                       'Voice corpus operation not completed: The reviewed copy is missing. Save to a new file.')
            check('missing copy error focuses exact localized status',
                  pump(lambda: status.GetValue() == missing and wx.Window.FindFocus() == status))
            spoken(missing_mark, status, ['Перевірену копію не знайдено', 'Збережіть її в новий файл']
                   if language == 'uk' else ['The reviewed copy is missing', 'Save to a new file'])
            check('missing copy is not silently recreated and pending edits survive',
                  not target.exists() and review.dirty and review.row(0)['text'] == recovered_text)
            missing_rows = observe(app, [dict(control=names[5], hwnd=int(status.GetHandle()),
                                              value_pattern='multiline', expected_value=missing)], 10)
            assert not errors, errors
            records.extend(missing_rows)
            check('missing status exact provider handle', len(missing_rows) == 1
                  and missing_rows[0]['hwnd'] == int(status.GetHandle()))
            for provider in ('uia', 'msaa'):
                value = missing_rows[0][provider].get('value_observation', {})
                check(provider + ' complete missing copy status',
                      value.get('result') == 'OBSERVED' and value.get('complete') is True
                      and value.get('value', '').replace('\r\n', '\n') == missing)
            target.write_bytes(saved_bytes)
            transcript.SetFocus()
            check('transcript focused before retry', pump(lambda: wx.Window.FindFocus() == transcript))
            check('native Ctrl+S recovery injected', simulator.Char(ord('S'), wx.MOD_CONTROL))
            check('retry saves pending edit and focuses status',
                  pump(lambda: json.loads(target.read_text(encoding='utf-8'))[0]['text'] == recovered_text
                       and not review.dirty and wx.Window.FindFocus() == status))
            check('native Escape injected', simulator.Char(wx.WXK_ESCAPE))
        except BaseException as exc:
            errors.append(repr(exc))
            if dialog is not None and dialog.IsModal():
                dialog.EndModal(wx.ID_CANCEL)

    timer = wx.CallLater(120, inspect)
    watchdog = wx.CallLater(180000 if speech_observer is not None else 90000, abort)
    try:
        with patch.object(WavePlayer, 'play', side_effect=AssertionError('Content playback must not be admitted')) as play_guard:
            ui.show_voice_corpus_review(studio, review)
            play_guard.assert_not_called()
        assert not errors, errors
        assert clip.read_bytes() == original_audio
        assert not presenter._players and not presenter._holds and not presenter._requests
        assert not frame_messages
        assert original.read_bytes() == raw
        reopened = VoiceWorkshopReview(target, audio, continue_copy=True)
        assert reopened.row(0)['text'] == recovered_text
        assert reopened.row(0)['speaker'] == 'Speaker {user} & Україна'
        assert reopened.row(0)['language_id'] == 'uk-ua'
        assert reopened.row(0)['review_status'] == 'pending'
        assert not review.dirty
        assert pump(lambda: modal() is None)
        print(json.dumps(dict(language=language, checks=checks, providers=records,
              physical_keyboard='NOT_RUN', actual_nvda=('SPEECH_OBSERVED' if speech_observer is not None else 'NOT_RUN'),
              audio_playback='NOT_RUN', microphone='NOT_RUN', controlled_notification_readiness=True,
              actual_presenter_media_admission='PASS', native_file_picker='NOT_RUN'), ensure_ascii=True))
    finally:
        timer.Stop()
        watchdog.Stop()
        try:
            presenter.close()
        finally:
            frame.Destroy()
            app.Yield()
            del activation
        assert endpoint.closed
