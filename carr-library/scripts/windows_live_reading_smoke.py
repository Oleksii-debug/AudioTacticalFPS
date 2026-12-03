"""Actual installed Windows live-reader controls and SAPI PCM preparation.

A real native dialog, immutable source and selected installed SAPI voice are
used. No hardware playback, NVDA, word timing or language-quality claim.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
from time import monotonic
import traceback


def _english_sapi_selection(rows):
    """Select an English locale from the exact available SAPI 5 voice."""
    for index, voice in enumerate(rows):
        if not voice.available or voice.engine != 'sapi5':
            continue
        for code in voice.languages:
            if isinstance(code, str) and code.lower().split('-')[0] == 'en':
                return index, code
    return None


def _qualified_voice_identity(voice, language, settings, excerpt):
    """Attest the selected voice and language after actual PCM preparation."""
    if (not voice.available or voice.engine != 'sapi5'
            or not voice.id.startswith('sapi5:') or language not in voice.languages
            or language.lower().split('-')[0] != 'en'
            or settings.voice != voice.id or settings.language != language
            or excerpt.language != language):
        raise AssertionError('Prepared SAPI PCM does not match the selected English voice and locale.')
    return {'engine': voice.engine, 'voice_id': voice.id, 'voice_name': voice.name,
            'language': language, 'advertised_languages': list(voice.languages)}


def _ready_for_initial_refresh(window):
    """Wait for the real saved-choice discovery, never enable its controls."""
    if window.future is not None:
        return False
    if window.closed or window.close_pending or window.session is not None or window.playing:
        raise AssertionError('The native reader did not settle to an idle startup state.')
    button = window.controls['voices']
    if not button.IsThisEnabled():
        raise AssertionError('The idle native reader refresh button is intrinsically disabled.')
    return button.IsEnabled()


def _voice_choice_state(window, not_found):
    """Require a fresh unselected catalogue or the exact prior explicit choice."""
    from dataclasses import asdict
    from carr_library.audio.playback_processing import PlaybackControls
    from carr_library.reader.live_speech import SpeechSettings

    if window.session is not None or window.playing or window.player.path is not None:
        raise AssertionError('Voice discovery started an implicit speech or playback session.')
    saved, index = window._saved_choice, window.voice.GetSelection()
    if saved is None:
        if index != not_found:
            raise AssertionError('Fresh voice discovery selected an implicit voice.')
        return 'fresh'
    voice = next((row for row in window.voice_rows
                  if row.available and row.id == saved['speech']['voice']), None)
    compatible = voice is not None
    if compatible:
        try:
            SpeechSettings(**saved['speech']).check_voice(voice)
            PlaybackControls(**saved['playback'])
        except (TypeError, ValueError):
            compatible = False
    if not compatible:
        if index != not_found:
            raise AssertionError('An unavailable saved voice was replaced implicitly.')
        return 'unavailable'
    if (not 0 <= index < len(window.voice_rows)
            or window.voice_rows[index].id != saved['speech']['voice']
            or asdict(window._settings()) != saved['speech']
            or asdict(window._playback_settings()[0]) != saved['playback']):
        raise AssertionError('Native voice restoration changed the prior explicit settings.')
    return 'restored'


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--ui-language', choices=('en', 'uk'), default='en')
    args = parser.parse_args()
    if os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows required.', 'nvda': 'NOT_RUN'}))
        return 77
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio.engines import SAPI5Engine, VoiceRegistry
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.jobs import sha256_file
    from carr_library.operations import ResourceBroker
    from carr_library.reader.live_speech import SpeechPositionStore
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.reading_state import ReadingState
    from carr_library.ui.live_reading import LiveReadingDialog, native_offset, selected_source_offsets
    from carr_library.ui.live_reading_labels import reading_text

    checks, failures, timers, metrics = [], [], [], {}
    state = {'active': True, 'window': None, 'phase': 'ready', 'done': False}
    deadline = monotonic() + 90
    gui = wx.App(False)
    frame = wx.Frame(None, title='Live source reading acceptance')
    frame.ui_language = args.ui_language
    frame.Show()
    gui.SetTopWindow(frame)

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS:', name, flush=True)

    def press(button):
        if (not isinstance(button, wx.Button) or not button.IsThisEnabled()
                or not button.IsEnabled()):
            raise AssertionError('Expected an enabled native live-reader button.')
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        if not button.GetEventHandler().ProcessEvent(event):
            raise AssertionError('Native reader action was not handled.')

    with tempfile.TemporaryDirectory(prefix='carr-native-live-reader-') as temporary:
        root = Path(temporary)
        app = LibraryApp(root / 'library')
        workspace = app.create_workspace('Synthetic live reader')
        source = 'Prefix 😀.\r\nSelected source sentence 🦉. Second source sentence.\nLast paragraph.'
        book = app.add_text(workspace, 'Exact source — Україна', source)
        desk = ReadingDesk(app, workspace, book['edition'])
        page = desk.page(1)
        source = page.raw_text
        first = source.index('Selected')
        last = source.index(' Second')
        before = sha256(source.encode('utf-8')).hexdigest()
        registry = VoiceRegistry((SAPI5Engine(),))

        def load(ordinal, cancelled):
            if cancelled():
                raise InterruptedError('Native source reading cancelled.')
            result = desk.page(ordinal)
            if cancelled():
                raise InterruptedError('Native source reading cancelled.')
            return result

        def schedule():
            timers.append(wx.CallLater(20, poll))

        def poll():
            if not state['active']:
                return
            try:
                if monotonic() >= deadline:
                    raise TimeoutError('The native reader sequence exceeded its deadline.')
                window, phase = state['window'], state['phase']
                if (window is None or not window.dialog.IsModal()
                        or not window.dialog.IsShownOnScreen()):
                    schedule()
                    return
                if phase == 'ready':
                    if not _ready_for_initial_refresh(window):
                        schedule()
                        return
                    state['initial_choice'] = _voice_choice_state(window, wx.NOT_FOUND)
                    metrics['initial_choice'] = state['initial_choice']
                    check('named read-only native source control', isinstance(window.text, wx.TextCtrl)
                          and not window.text.IsEditable()
                          and window.dialog.GetName() == reading_text(window, 'Live source reading'))
                    required_actions = {'voices', 'language_voices', 'read', 'prepare', 'play', 'pause',
                                        'stop', 'seek', 'resume', 'where', 'close'}
                    controls = (*window.controls.values(), window.appearance_button, window.pacing_button)
                    check('required live reading actions are present and all buttons have native names',
                          required_actions <= window.controls.keys()
                          and all(isinstance(control, wx.Button) and control.GetName() for control in controls))
                    labels = []
                    def collect(control):
                        if isinstance(control, (wx.StaticText, wx.Button)):
                            labels.append(control.GetLabel())
                        for child in control.GetChildren():
                            collect(child)
                    collect(window.dialog)
                    mnemonics = [m.group(1).lower() for label in labels if (m := re.search('&([A-Za-z])', label))]
                    check('reader keyboard mnemonics are unique in the selected UI language',
                          len(mnemonics) == len(set(mnemonics)) == 14)
                    check('selected UI language reaches source, settings and action accessible names',
                          window.controls['read'].GetName() == ('Читати вголос' if args.ui_language == 'uk' else 'Read aloud')
                          and all('&' not in control.GetName() for control in controls)
                          and window.language.GetValue() == (
                               window._saved_choice['speech']['language']
                               if state['initial_choice'] == 'restored' else 'en'))
                    check('native emoji and newline selection identifies exact source',
                          selected_source_offsets(window.text, source) == (first, last))
                    for offset in (0, source.index('😀'), source.index('😀') + 1, first, last, len(source)):
                        position = native_offset(window.text, source, offset)
                        window.text.SetSelection(position, position)
                        check('native Unicode cursor roundtrip ' + str(offset),
                              selected_source_offsets(window.text, source) == (offset, offset))
                    window._select((first, last))
                    check('native reading range includes whole book', 'book' in window.modes)
                    press(window.controls['voices'])
                    state['phase'] = 'voices'
                elif phase == 'voices':
                    if window.future is not None:
                        schedule()
                        return
                    selection = _english_sapi_selection(window.voice_rows)
                    check('actual installed English SAPI voice enumerated', selection is not None)
                    choice_state = _voice_choice_state(window, wx.NOT_FOUND)
                    check('voice enumeration retains its exact fresh or restored state',
                          choice_state == state['initial_choice'])
                    if choice_state == 'fresh':
                        check('voice enumeration requires explicit selection',
                              window.voice.GetSelection() == wx.NOT_FOUND)
                    else:
                        check('voice enumeration preserves only the prior explicit settings', True)
                    index, language = selection
                    state['selected_voice'] = window.voice_rows[index]
                    state['selected_language'] = language
                    window.voice.SetSelection(index)
                    window.language.ChangeValue(language)
                    event = wx.CommandEvent(wx.EVT_CHOICE.typeId, window.voice.GetId())
                    event.SetEventObject(window.voice)
                    window.voice.GetEventHandler().ProcessEvent(event)
                    check('unsupported SAPI pitch control stays disabled',
                          not window.pitch.IsThisEnabled() and not window.pitch.IsEnabled())
                    check('independent playback pitch remains available for SAPI',
                          isinstance(window.playback_pitch, wx.TextCtrl) and window.playback_pitch.IsEnabled())
                    window.playback_speed.ChangeValue('1.5')
                    window.playback_pitch.ChangeValue('3')
                    window.playback_volume.ChangeValue('0.6')
                    window.playback_pan.ChangeValue('-0.25')
                    window.mode.SetSelection(window.modes.index('selection'))
                    window.voice.SetFocus()
                    state['phase'] = 'focus'
                elif phase == 'focus':
                    if wx.Window.FindFocus() is not window.voice:
                        schedule()
                        return
                    check('actual native keyboard focus reaches selected voice', True)
                    press(window.controls['prepare'])
                    state['phase'] = 'prepared'
                elif phase == 'prepared':
                    if window.future is not None:
                        schedule()
                        return
                    check('actual SAPI utterance became prepared PCM', window.session is not None
                          and window.session.current is not None)
                    excerpt = window.session.current
                    metrics['voice'] = _qualified_voice_identity(
                        state['selected_voice'], state['selected_language'], window.session.settings, excerpt)
                    check('actual prepared SAPI voice and requested English locale agree', True)
                    info = wav_info(excerpt.path)
                    metrics.update(frames=info.frames, sample_rate=info.rate,
                                   pcm_sha256=sha256_file(excerpt.path), source_sha256=before)
                    check('measured PCM and exact spoken source digest', info.frames > 0
                          and excerpt.text_sha256 == sha256(source[first:last].encode('utf-8')).hexdigest())
                    check('prepared excerpt highlights exact native source range',
                          selected_source_offsets(window.text, source) == (first, last))
                    check('preparing does not start a device or advance cursor',
                          not window.playing and window.player.path is None and window.session.cursor == first)
                    controlled = window.session._prepared_playback
                    check('actual SAPI PCM receives independent FFmpeg playback controls',
                          controlled is not None and controlled.audio != excerpt.path
                          and wav_info(controlled.audio).frames == round(info.frames / 1.5)
                          and controlled.source_sha256 == metrics['pcm_sha256'])
                    check('stretched reader labels original-time mapping as estimated',
                          window.session.source_time_accuracy == 'estimated_after_time_stretch'
                          and window.session.source_to_audio(controlled.source_duration) == controlled.audio_duration)
                    check('preparation retains controlled PCM and keeps exact original source',
                          controlled._reader is not None and sha256_file(excerpt.path) == metrics['pcm_sha256']
                          and window.session.text == source)
                    state['controlled_pcm'] = controlled.audio
                    metrics['controlled_pcm_sha256'] = sha256_file(controlled.audio)
                    metrics['controlled_frames'] = controlled.audio_frames
                    state['temporary_pcm'] = excerpt.path
                    press(window.controls['stop'])
                    state['phase'] = 'stopped'
                elif phase == 'stopped':
                    if window.future is not None or window.session is not None:
                        schedule()
                        return
                    row = SpeechPositionStore(app.root).load(source, page.location)
                    check('stop retains only the last completed text cursor',
                          row is not None and row['cursor'] == first)
                    check('stop releases private utterance PCM', not state['temporary_pcm'].exists())
                    check('stop releases independent playback PCM', not state['controlled_pcm'].exists())
                    check('book resume is exact source-bound',
                          ReadingState(app.root).resume(workspace, book['edition']) == page.location)
                    check('speech resource reservation is released', ResourceBroker.for_app(app.root).snapshot()['leases'] == [])
                    window._select((0, 0))
                    press(window.controls['resume'])
                    state['phase'] = 'restored'
                elif phase == 'restored':
                    if window.future is not None:
                        schedule()
                        return
                    check('restored cursor uses exact native character position',
                          selected_source_offsets(window.text, source) == (first, first)
                          and window.modes[window.mode.GetSelection()] == 'cursor')
                    press(window.controls['where'])
                    check('where-am-I is exposed through named native status',
                          reading_text(window, 'Source location {ordinal} of {total}. ', ordinal=1, total=1)
                          in window.status.GetValue())
                    state['done'] = True
                    state['phase'] = 'closing'
                    press(window.controls['close'])
                    return
                schedule()
            except BaseException:
                failures.append(traceback.format_exc())
                state['active'] = False
                if state['window'] is not None:
                    state['window'].close()

        def ready(window):
            state['window'] = window
            schedule()

        window = LiveReadingDialog(frame, app.root, source, title=page.title,
            cursor=first, selection=(first, last), location=page.location,
            source_loader=load, registry=registry, on_ready=ready)
        window.show()
        state['active'] = False
        for timer in timers:
            timer.Stop()
        check('native modal exits only after reader owners settle',
              window.closed and window.future is None and window.session is None)
        check('immutable source remains byte-identical after the native workflow',
              desk.page(1).raw_text == source and sha256(source.encode('utf-8')).hexdigest() == before)
    frame.Destroy()
    if failures:
        print('\n'.join(failures), flush=True)
    result = {'status': 'PASS' if state['done'] and not failures else 'FAIL',
              'ui_language': args.ui_language,
              'checks': checks, 'actual_sapi_pcm': metrics, 'native_controls': 'EXECUTED',
              'physical_playback': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN',
              'word_alignment': 'NOT_CLAIMED', 'language_quality': 'NOT_CLAIMED'}
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())

