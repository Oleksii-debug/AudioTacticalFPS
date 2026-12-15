"""Native independent player locale/focus route; never opens an audio device."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from time import monotonic
import traceback
import wave

def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', required=True, choices=('en', 'uk'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if os.name != 'nt':
        raise RuntimeError('Native Windows required.')
    import wx
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.player import WavePlayer
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.ui.playback_controls import PlaybackControlsDialog, PlaybackWorkspace

    uk = args.language == 'uk'
    checks, failures = [], []
    restored_configuration = None
    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def focused(control):
        current = wx.Window.FindFocus()
        while current is not None:
            if current == control:
                return True
            current = current.GetParent()
        return False

    def press(button):
        assert button.IsEnabled()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event)

    gui = wx.App(False)
    frame = wx.Frame(None, title='Independent playback locale acceptance')
    opener = wx.Button(frame, label='Open player')
    frame.Show()
    gui.SetTopWindow(frame)
    opener.SetFocus()
    timers = []
    status = 'FAIL'
    try:
        with tempfile.TemporaryDirectory(prefix='carr-playback-locale-') as tmp:
            # Windows may return an 8.3 alias for the temporary directory.
            # The player canonicalizes queue paths; compare the same identity.
            root = Path(tmp).resolve(strict=True)
            library = root / 'library'
            library.mkdir()
            original = root / 'Україна {джерело}.wav'
            with wave.open(str(original), 'wb') as stream:
                stream.setparams((1, 2, 8000, 8000, 'NONE', 'PCM'))
                stream.writeframes(b'\x20\x00' * 8000)
            before = sha256(original.read_bytes()).hexdigest()
            player = WavePlayer()
            player.set_playlist([original])
            ffmpeg = resolve_ffmpeg()
            check('local pinned FFmpeg available', ffmpeg is not None)
            workspace = PlaybackWorkspace(player, original, library_root=library, ffmpeg=ffmpeg)
            state = {'phase': 'initial', 'done': False}
            deadline = monotonic() + 90
            with ThreadPoolExecutor(max_workers=1) as executor:
                window = PlaybackControlsDialog(frame, workspace, executor=executor, language=args.language)
                def schedule():
                    timers.append(wx.CallLater(30, drive))
                def drive():
                    try:
                        if monotonic() > deadline:
                            raise TimeoutError('Native locale route exceeded its deadline')
                        phase = state['phase']
                        if not window.dialog.IsModal():
                            schedule()
                            return
                        if phase == 'initial':
                            check('native modal owns parent', window.dialog.GetParent() is frame and not frame.IsEnabled())
                            check('localized dialog title', window.dialog.GetTitle() == (
                                'Незалежні параметри відтворення' if uk else 'Independent playback controls'))
                            check('localized accessible dialog name', window.dialog.GetName() == (
                                'Незалежні параметри відтворення вибраного запису' if uk else 'Independent playback controls for the selected recording'))
                            labels = (
                                ('Множник швидкості відтворення', 'Висота тону відтворення, півтони',
                                 'Гучність відтворення; нуль вимикає звук',
                                 'Баланс стерео; мінус один — ліворуч, плюс один — праворуч',
                                 'Ліміт тимчасового PCM, МіБ', 'Ліміт часу підготовки й відновлення, секунди')
                                if uk else ('Playback speed multiplier', 'Playback pitch in semitones',
                                'Playback volume; zero mutes', 'Stereo balance; minus one left, plus one right',
                                'Temporary PCM allowance in MiB', 'Preparation and restore allowance in seconds'))
                            check('all six exact localized native field names',
                                  tuple(field.GetName() for field in window.fields.values()) == labels)
                            names = (
                                ('Підготувати копію для відтворення', 'Нові параметри відтворення',
                                 'Скасувати підготовку', 'Відтворити підготовлену копію',
                                 'Призупинити / продовжити', 'Перейти до позиції в оригіналі',
                                 'Зупинити відтворення', 'Закрити параметри відтворення й відновити зупинений список')
                                if uk else ('Prepare playback copy', 'New playback settings', 'Cancel preparation',
                                'Play prepared copy', 'Pause / resume', 'Go to original position',
                                'Stop playback', 'Close playback controls and restore the stopped playlist'))
                            check('all eight exact localized native action names',
                                  tuple(button.GetName() for button in window.buttons.values()) == names)
                            check('position accessible name', window.position.GetName() == (
                                'Позиція в оригінальному записі, секунди' if uk else 'Original recording position in seconds'))
                            check('read-only localized status name', not window.status.IsEditable() and window.status.GetName() == (
                                'Стан підготовленого відтворення й точність часу джерела' if uk else
                                'Prepared playback status and source-time qualification'))
                            check('initial state explicitly refuses automatic playback', (
                                'Підготовка не запускає звук.' if uk else 'Prepare does not play audio.') in window.status.GetValue())
                            def descendants(parent):
                                for child in parent.GetChildren():
                                    yield child
                                    yield from descendants(child)
                            check('Unicode source name preserved verbatim including braces',
                                  any(isinstance(c, wx.StaticText) and c.GetLabel() ==
                                      (('Запис: ' if uk else 'Recording: ') + original.name)
                                      for c in descendants(window.dialog)))
                            window.fields['speed'].SetFocus()
                            state['phase'] = 'focus'
                        elif phase == 'focus':
                            check('actual native focus enters named control', focused(window.fields['speed']))
                            window.fields['speed'].Navigate(wx.NavigationKeyEvent.IsForward)
                            state['phase'] = 'navigate'
                        elif phase == 'navigate':
                            check('native forward navigation reaches pitch', focused(window.fields['pitch']))
                            window.fields['speed'].SetValue(1.25)
                            window.fields['pitch'].SetValue(3)
                            window.fields['volume'].SetValue(.5)
                            window.fields['pan'].SetValue(-.25)
                            window.fields['bytes'].SetValue(8)
                            window.fields['seconds'].SetValue(20)
                            press(window.buttons['prepare'])
                            state['phase'] = 'prepared'
                        elif phase == 'prepared':
                            if window.busy:
                                schedule()
                                return
                            check('actual independent PCM prepared', workspace.selection is not None)
                            pcm = workspace.selection.prepared
                            info = wav_info(pcm.audio)
                            check('real FFmpeg speed and stereo frames', (info.frames, info.channels) == (6400, 2))
                            check('prepared exact controls', (pcm.controls.speed, pcm.controls.pitch_semitones,
                                  pcm.controls.volume, pcm.controls.pan) == (1.25, 3, .5, -.25))
                            check('honest localized mapping and no device start',
                                  (('оцінка після зміни темпу або висоти тону' if uk else 'estimated_after_time_stretch')
                                  in window.status.GetValue()) and player.path is None and player.status().state == 'stopped')
                            window.position.ChangeValue('0,25' if uk else '0.25')
                            window.position.SetFocus()
                            state['phase'] = 'position'
                        elif phase == 'position':
                            check('native focus reaches original position', focused(window.position))
                            check('localized position parsed without changing numeric value', window._number() == .25)
                            press(window.buttons['seek'])
                            check('localized pre-play seek refusal, no device start',
                                  ('Почніть відтворення підготовленого запису перед переходом до позиції.' if uk else
                                   'Start the prepared recording before seeking.') == window.status.GetValue()
                                  and player.path is None)
                            window.position.ChangeValue('nan')
                            press(window.buttons['play'])
                            check('invalid position rejected without device start',
                                  ('Введіть скінченне десяткове число.' if uk else 'Original recording position') in window.status.GetValue()
                                  and player.path is None and workspace.selection is not None)
                            window.position.ChangeValue('1.01')
                            press(window.buttons['play'])
                            check('out-of-range position retains actual bounds and PCM',
                                  ('Позиція в оригінальному записі має бути скінченним числом від 0 до 1.0.' if uk else
                                   'Original recording position must be a finite number between 0 and 1.0.') == window.status.GetValue()
                                  and player.path is None and workspace.selection is not None)
                            window.position.ChangeValue('0,25' if uk else '0.25')
                            window.position.SetFocus()
                            state['phase'] = 'refresh'
                        elif phase == 'refresh':
                            window.report('unknown diagnostic: Україна {source}')
                            window.tick()
                            check('literal unknown diagnostic and focus preserved', focused(window.position)
                                  and window.status.GetValue() == 'unknown diagnostic: Україна {source}'
                                  and window.position.GetValue() == ('0,25' if uk else '0.25'))
                            press(window.buttons['stop'])
                            check('localized stop status and prepared copy remains checked',
                                  ('Підготовлене відтворення зупинено; перевірена копія залишається доступною.' if uk else
                                   'Prepared playback stopped; its checked copy remains available.') == window.status.GetValue()
                                  and workspace.selection.prepared.ready() == workspace.selection.prepared.audio)
                            state['done'] = True
                            press(window.buttons['close'])
                            return
                        schedule()
                    except Exception:
                        failures.append(traceback.format_exc())
                        window.close()
                schedule()
                window.show()
                check('native route reached close and worker settled', state['done'] and workspace.closed)
            check('original recording bytes unchanged', sha256(original.read_bytes()).hexdigest() == before)
            restored_queue = tuple(player.playlist)
            restored_state = player.status().state
            restored_configuration = dict(expected_queue=[str(original)],
                                          actual_queue=[str(path) for path in restored_queue],
                                          state=restored_state)
            print('RESTORED:', json.dumps(restored_configuration, ensure_ascii=False), flush=True)
            check('exact original queue restored', restored_queue == (original,))
            check('restored queue remains stopped', restored_state == 'stopped')
            check('parent enabled after modal', frame.IsEnabled())
            player.close()
            status = 'PASS' if not failures else 'FAIL'
    except Exception:
        failures.append(traceback.format_exc())
    finally:
        for timer in timers:
            timer.Stop()
        frame.Destroy()
        receipt = dict(status=status, language=args.language, checks=checks, failures=failures,
                       restored_configuration=restored_configuration,
                       actual_ffmpeg='PASS' if status == 'PASS' else 'UNCONFIRMED',
                       physical_audio='NOT_RUN', physical_keyboard='NOT_RUN', nvda='NOT_RUN')
        args.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(receipt, ensure_ascii=False), flush=True)
    return 0 if status == 'PASS' else 1

if __name__ == '__main__':
    raise SystemExit(main())
