"""Actual installed Windows live-reader controls and SAPI PCM preparation.

A real native dialog, immutable source and selected installed SAPI voice are
used. No hardware playback, NVDA, word timing or language-quality claim.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from time import monotonic
import traceback


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.parse_args()
    if os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows required.', 'nvda': 'NOT_RUN'}))
        return 77
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio.engines import SAPI5Engine, VoiceRegistry
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.jobs import sha256_file
    from carr_library.operations import ResourceBroker
    from carr_library.reader.live_speech import SpeechPositionStore, PAUSE_FIELDS
    from carr_library.reader import live_speech as speech_module
    from carr_library.ui import live_reading as reading_module
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.reading_state import ReadingState
    from carr_library.ui.live_reading import LiveReadingDialog, native_offset, selected_source_offsets

    checks, failures, timers, metrics = [], [], [], {}
    state = {'active': True, 'window': None, 'phase': 'ready', 'done': False}
    deadline = monotonic() + 90
    gui = wx.App(False)
    frame = wx.Frame(None, title='Live source reading acceptance')
    frame.Show()
    gui.SetTopWindow(frame)

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS:', name, flush=True)

    def press(button):
        if not isinstance(button, wx.Button) or not button.IsEnabled():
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
        check('pause and live-reader modules are actually installed', all(
            'site-packages' in [part.casefold() for part in Path(module.__file__).parts]
            for module in (speech_module, reading_module)))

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
                if window is None or not window.dialog.IsModal():
                    schedule()
                    return
                if phase == 'ready':
                    check('named read-only native source control', isinstance(window.text, wx.TextCtrl)
                          and not window.text.IsEditable() and window.dialog.GetName() == 'Live source reading')
                    check('all fourteen live reading and preference actions are native and named',
                          set(window.controls) == {'voices', 'read', 'prepare', 'play', 'pause', 'stop',
                              'seek', 'resume', 'where', 'close', 'favorite', 'voice_default',
                              'use_voice_default', 'clear_voice_default'}
                          and all(isinstance(control, wx.Button) and control.GetName()
                                  for control in window.controls.values()))
                    check('native emoji and newline selection identifies exact source',
                          selected_source_offsets(window.text, source) == (first, last))
                    for offset in (0, source.index('😀'), source.index('😀') + 1, first, last, len(source)):
                        position = native_offset(window.text, source, offset)
                        window.text.SetSelection(position, position)
                        check('native Unicode cursor roundtrip ' + str(offset),
                              selected_source_offsets(window.text, source) == (offset, offset))
                    window._select((first, last))
                    check('native reading range includes whole book', 'book' in window.modes)
                    check('three native local pause controls start at the legacy zero defaults', all(
                        isinstance(getattr(window, name), wx.TextCtrl)
                        and getattr(window, name).GetValue() == '0'
                        and 'milliseconds' in getattr(window, name).GetName()
                        for name in PAUSE_FIELDS))
                    press(window.controls['voices'])
                    state['phase'] = 'voices'
                elif phase == 'voices':
                    if window.future is not None:
                        schedule()
                        return
                    eligible = [index for index, voice in enumerate(window.voice_rows)
                                if voice.available and any(code.lower().split('-')[0] == 'en'
                                                           for code in voice.languages)]
                    check('actual installed English SAPI voice enumerated', bool(eligible))
                    check('voice enumeration requires explicit selection', window.voice.GetSelection() == wx.NOT_FOUND)
                    index = eligible[0]
                    window.voice.SetSelection(index)
                    window.language.ChangeValue(window.voice_rows[index].languages[0])
                    event = wx.CommandEvent(wx.EVT_CHOICE.typeId, window.voice.GetId())
                    event.SetEventObject(window.voice)
                    window.voice.GetEventHandler().ProcessEvent(event)
                    check('unsupported SAPI pitch control stays disabled', not window.pitch.IsEnabled())
                    check('independent playback pitch remains available for SAPI',
                          isinstance(window.playback_pitch, wx.TextCtrl) and window.playback_pitch.IsEnabled())
                    window.playback_speed.ChangeValue('1.5')
                    window.playback_pitch.ChangeValue('3')
                    window.playback_volume.ChangeValue('0.6')
                    window.playback_pan.ChangeValue('-0.25')
                    window.mode.SetSelection(window.modes.index('selection'))
                    state['selected_voice'] = index
                    press(window.controls['favorite'])
                    state['phase'] = 'favorite'
                elif phase == 'favorite':
                    if window.future is not None:
                        schedule()
                        return
                    voice = window.voice_rows[state['selected_voice']]
                    check('native favorite button persists the exact selected local voice',
                          voice.id in SpeechPositionStore(app.root).preferences().favorites
                          and window.voice.GetString(state['selected_voice']).startswith('Favorite: '))
                    check('saving a voice preference neither synthesizes nor plays',
                          window.session is None and window.player.path is None and not window.playing)
                    press(window.controls['voice_default'])
                    state['phase'] = 'voice-default'
                elif phase == 'voice-default':
                    if window.future is not None:
                        schedule()
                        return
                    voice = window.voice_rows[state['selected_voice']]
                    check('native language default binds the current selected voice identity',
                          SpeechPositionStore(app.root).preferences().selected(
                              window.language.GetValue(), window.voice_rows) == voice)
                    window.voice.SetSelection(wx.NOT_FOUND)
                    press(window.controls['use_voice_default'])
                    check('using the saved language default selects only that exact voice',
                          window.voice.GetSelection() == state['selected_voice']
                          and window.session is None and not window.playing)
                    press(window.controls['clear_voice_default'])
                    state['phase'] = 'clear-voice-default'
                elif phase == 'clear-voice-default':
                    if window.future is not None:
                        schedule()
                        return
                    window.voice.SetSelection(wx.NOT_FOUND)
                    press(window.controls['use_voice_default'])
                    check('clearing the saved language default leaves no implicit fallback',
                          window.voice.GetSelection() == wx.NOT_FOUND
                          and SpeechPositionStore(app.root).preferences().selected(
                              window.language.GetValue(), window.voice_rows) is None)
                    window.voice.SetSelection(state['selected_voice'])
                    press(window.controls['favorite'])
                    state['phase'] = 'remove-favorite'
                elif phase == 'remove-favorite':
                    if window.future is not None:
                        schedule()
                        return
                    check('native favorite removal is persisted without starting playback',
                          window.voice_rows[state['selected_voice']].id not in
                          SpeechPositionStore(app.root).preferences().favorites
                          and window.session is None and not window.playing)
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
                          'Source location 1 of 1.' in window.status.GetValue())
                    window.playback_speed.ChangeValue('1')
                    window.playback_pitch.ChangeValue('0')
                    window.playback_volume.ChangeValue('1')
                    window.playback_pan.ChangeValue('0')
                    for name, value in zip(PAUSE_FIELDS, ('250', '500', '750')):
                        getattr(window, name).ChangeValue(value)
                    window.mode.SetSelection(window.modes.index('cursor'))
                    window.paragraph_pause_ms.ChangeValue('-1')
                    press(window.controls['prepare'])
                    check('invalid local pause is refused before a new native worker starts',
                          window.future is None and window.session is None
                          and 'milliseconds' in window.status.GetValue())
                    window.paragraph_pause_ms.ChangeValue('500')
                    press(window.controls['prepare'])
                    state['phase'] = 'pause-prepared'
                elif phase == 'pause-prepared':
                    if window.future is not None:
                        schedule()
                        return
                    check('actual selected SAPI completes paced preparation',
                          window.session is not None and window.session.current is not None)
                    excerpt = window.session.current
                    info = wav_info(excerpt.path)
                    with excerpt.path.open('rb') as stream:
                        stream.seek(info.data_offset)
                        pcm = stream.read(info.data_size)
                    speech_bytes = excerpt.speech_frames * info.channels * 2
                    check('actual sentence pause has exact rounded PCM frames',
                          excerpt.pause_kind == 'sentence'
                          and excerpt.pause_frames == (info.rate * 250 + 500) // 1000
                          and info.frames == excerpt.speech_frames + excerpt.pause_frames)
                    check('actual selected speech stays nonempty before exact zero PCM',
                          excerpt.speech_frames > 0 and any(pcm[:speech_bytes])
                          and pcm[speech_bytes:] == b'\0' * (excerpt.pause_frames * info.channels * 2))
                    check('pause assembly retains exact source range without playback or cursor advance',
                          excerpt.selection.start == first and excerpt.selection.end == last
                          and selected_source_offsets(window.text, source) == (first, last)
                          and window.session.cursor == first and not window.playing
                          and window.player.path is None and window.session.text == source)
                    metrics['pause_frames'] = excerpt.pause_frames
                    metrics['paused_speech_frames'] = excerpt.speech_frames
                    metrics['paused_pcm_sha256'] = sha256_file(excerpt.path)
                    state['paused_pcm'] = excerpt.path
                    press(window.controls['stop'])
                    state['phase'] = 'pause-stopped'
                elif phase == 'pause-stopped':
                    if window.future is not None or window.session is not None:
                        schedule()
                        return
                    row = SpeechPositionStore(app.root).load(source, page.location)
                    check('paced stop preserves typed settings and only the completed source cursor',
                          row['cursor'] == first
                          and tuple(row['settings'][name] for name in PAUSE_FIELDS) == (250, 500, 750))
                    check('paced stop releases actual native preparation and all shared leases',
                          not state['paused_pcm'].exists()
                          and ResourceBroker.for_app(app.root).snapshot()['leases'] == [])
                    for name in PAUSE_FIELDS:
                        getattr(window, name).ChangeValue('0')
                    press(window.controls['resume'])
                    state['phase'] = 'pause-restored'
                elif phase == 'pause-restored':
                    if window.future is not None:
                        schedule()
                        return
                    check('native checkpoint restore recovers pauses without activation',
                          tuple(getattr(window, name).GetValue() for name in PAUSE_FIELDS) == ('250', '500', '750')
                          and window.session is None and not window.playing
                          and selected_source_offsets(window.text, source) == (first, first))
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
              'checks': checks, 'actual_sapi_pcm': metrics, 'native_controls': 'EXECUTED',
              'physical_playback': 'NOT_RUN', 'nvda': 'NOT_RUN',
              'word_alignment': 'NOT_CLAIMED', 'language_quality': 'NOT_CLAIMED'}
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())

