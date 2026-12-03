"""Accessible explicit FFmpeg selection over the shared supervised lifecycle."""
from pathlib import Path

from ..audio.local_runtime import LocalRuntimeStore, RuntimeSelection
from .studio_dialog_language import accessible_caption, dialog_translator
from .transcription_dialog import TranscriptionSession, _error_text

_UK = {
    'Local audio component': 'Локальний аудіокомпонент',
    'Saved FFmpeg selection for this computer': 'Збережений вибір FFmpeg для цього комп’ютера',
    'Choose FFmpeg from the complete folder prepared by SetupLocalAudio.cmd. Save the reviewed choice once for reader, book audio and Audio Studio. This setting stays on this computer; explicitly chosen paths still take precedence.': 'Виберіть FFmpeg із повної папки, яку підготував SetupLocalAudio.cmd. Збережіть перевірений вибір один раз для читалки, книжкового аудіо й Аудіостудії. Налаштування залишається на цьому комп’ютері; явно вибрані шляхи мають пріоритет.',
    'Saved or reviewed local audio component': 'Збережений або перевірений локальний аудіокомпонент',
    'Local audio selection progress and errors': 'Перебіг вибору локального аудіокомпонента та помилки',
    'Choose and &review FFmpeg...': 'Вибрати й перевірити FFmpeg... (&R)',
    '&Save reviewed choice': 'Зберегти перевірений вибір (&S)',
    'Rechec&k saved component': 'Повторно перевірити збережений компонент (&K)',
    '&Forget saved choice...': 'Забути збережений вибір... (&F)',
    'S&top verification': 'Зупинити перевірку (&T)',
    '&Close': 'Закрити (&C)',
    'No saved local audio component. Basic Windows SAPI reading does not need FFmpeg.': 'Збереженого локального аудіокомпонента немає. Базове читання через Windows SAPI не потребує FFmpeg.',
    'The saved component is checked again before each use. Choose Recheck to review it now.': 'Перед кожним використанням збережений компонент перевіряється знову. Для перевірки зараз натисніть «Повторно перевірити».',
    'FFmpeg: {path}\nManifest SHA-256: {sha}': 'FFmpeg: {path}\nSHA-256 маніфесту: {sha}',
    'Choose ffmpeg.exe from the prepared runtime folder': 'Виберіть ffmpeg.exe з підготовленої папки runtime',
    'FFmpeg executable (ffmpeg.exe)|ffmpeg.exe': 'Виконуваний файл FFmpeg (ffmpeg.exe)|ffmpeg.exe',
    'Choose ffmpeg.exe, with its companion files in the same prepared folder.': 'Виберіть ffmpeg.exe; супутні файли мають залишатися в тій самій підготовленій папці.',
    'Verifying the complete local audio component': 'Перевірка повного локального аудіокомпонента',
    'Verified. Choose Save reviewed choice to use this component. Nothing has been executed.': 'Перевірено. Натисніть «Зберегти перевірений вибір», щоб використовувати цей компонент. Нічого не запускалося.',
    'Saving the verified local audio choice': 'Збереження перевіреного локального аудіокомпонента',
    'Saved. New reader, book audio and Audio Studio operations can use this component without command-line settings.': 'Збережено. Нові операції читалки, книжкового аудіо й Аудіостудії можуть використовувати компонент без налаштувань у командному рядку.',
    'Forget the saved local audio choice? Runtime files, books and audio exports will remain unchanged.': 'Забути збережений вибір локального аудіокомпонента? Файли компонента, книги й аудіоекспорти залишаться незмінними.',
    'Forget local audio choice': 'Забути вибір аудіокомпонента',
    'Forgetting the saved local audio choice': 'Видалення збереженого вибору аудіокомпонента',
    'Saved choice forgotten. The prepared files remain available for a later explicit selection.': 'Збережений вибір видалено. Підготовлені файли доступні для подальшого явного вибору.',
    'The audio review is no longer current. Choose the component again.': 'Перевірка аудіокомпонента вже неактуальна. Виберіть компонент знову.',
    'The saved audio selection changed. Refresh and review the current choice.': 'Збережений вибір аудіокомпонента змінився. Відкрийте налаштування знову й перевірте поточний вибір.',
    'The selected audio runtime manifest changed; review the local component again.': 'Маніфест вибраного аудіокомпонента змінився; перевірте компонент знову.',
    'Local audio verification cancelled.': 'Перевірку локального аудіокомпонента скасовано.',
    'Stopped. Prepared inputs and completed files remain available for review.': 'Зупинено. Підготовлені та завершені файли залишаються доступними для перевірки.',
    'Stopping; waiting for the current worker and file checks to finish.': 'Зупинення; очікування завершення виконавця та перевірок файлів.',
    'Finish or stop the current operation before starting another.': 'Завершіть або зупиніть поточну операцію перед запуском іншої.',
    'The local operation did not start.': 'Локальна операція не запустилася.',
    'The saved local audio selection needs review. Open Local engine profiles, Local audio component to review or forget the saved selection.': 'Збережений вибір аудіокомпонента потребує перевірки. Виберіть і перевірте компонент знову або натисніть «Забути збережений вибір».',
}


class LocalAudioSettingsDialog:
    def __init__(self, frame, *, parent=None, store=None):
        import wx
        self.wx, self.frame = wx, frame
        self._translate = dialog_translator(frame, _UK)
        self.store = store if store is not None else LocalRuntimeStore()
        self.snapshot = self.reviewed = None
        self._projecting = False
        self.dialog = wx.Dialog(parent or frame, title=self._text('Local audio component'),
            size=(800, 480), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        try:
            self.dialog.SetName(self._text('Saved FFmpeg selection for this computer'))
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter,
                changed=self.controls, report=self.report, close=self._finish_close)
            for key, handler in dict(choose=self.choose, save=self.save, review=self.review,
                    forget=self.forget, stop=self.stop, close=self.close).items():
                self.buttons[key].Bind(wx.EVT_BUTTON, handler)
            self.dialog.Bind(wx.EVT_CLOSE, self.close)
            self.refresh()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _text(self, message, **values):
        return self._translate(message, **values)

    def _build(self):
        wx, window = self.wx, self.dialog
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(window, label=self._text(
            'Choose FFmpeg from the complete folder prepared by SetupLocalAudio.cmd. '
            'Save the reviewed choice once for reader, book audio and Audio Studio. '
            'This setting stays on this computer; explicitly chosen paths still take precedence.')),
            0, wx.EXPAND | wx.ALL, 6)
        self.details = wx.TextCtrl(window, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.details.SetName(self._text('Saved or reviewed local audio component'))
        layout.Add(self.details, 1, wx.EXPAND | wx.ALL, 5)
        self.status = wx.TextCtrl(window, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 90))
        self.status.SetName(self._text('Local audio selection progress and errors'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 5)
        self.buttons = {}
        row = wx.WrapSizer(wx.HORIZONTAL)
        for key, caption in (('choose', 'Choose and &review FFmpeg...'),
                ('save', '&Save reviewed choice'), ('review', 'Rechec&k saved component'),
                ('forget', '&Forget saved choice...'), ('stop', 'S&top verification'), ('close', '&Close')):
            caption = self._text(caption)
            button = wx.Button(window, id=wx.ID_CLOSE if key == 'close' else wx.ID_ANY, label=caption)
            button.SetName(accessible_caption(caption).replace('...', ''))
            self.buttons[key] = button
            row.Add(button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        window.SetSizer(layout)
        window.SetEscapeId(wx.ID_CLOSE)

    def _idle(self):
        return (not self.session.busy and not self.session.close_requested
                and self.session.current() and not self._projecting)

    def controls(self):
        if self.session.closed:
            return
        idle = self._idle()
        self.buttons['choose'].Enable(idle)
        self.buttons['save'].Enable(idle and self.reviewed is not None)
        self.buttons['review'].Enable(idle and self.snapshot is not None and self.snapshot.selection is not None)
        self.buttons['forget'].Enable(idle and self.snapshot is not None and self.snapshot.sha256 is not None)
        self.buttons['stop'].Enable(self.session.busy and not self.session.close_requested)

    def report(self, value):
        if self.session.current():
            self.status.ChangeValue(self._text(str(value)))
            self.status.SetInsertionPoint(0)

    def _details(self, selected):
        return self._text('FFmpeg: {path}\nManifest SHA-256: {sha}',
            path=str(Path(selected.directory) / 'ffmpeg.exe'), sha=selected.manifest_sha256)

    def refresh(self):
        if not self._idle():
            return
        self._projecting = True
        self.snapshot = self.reviewed = None
        try:
            snapshot = self.store.snapshot()
            if not self.session.current() or self.session.close_requested:
                return
            self.details.ChangeValue(self._details(snapshot.selection) if snapshot.selection else '')
            self.snapshot = snapshot
            self.report(snapshot.error or (
                'The saved component is checked again before each use. Choose Recheck to review it now.'
                if snapshot.selection else 'No saved local audio component. Basic Windows SAPI reading does not need FFmpeg.'))
        except Exception as error:
            self.report(_error_text(error))
        finally:
            self._projecting = False
            self.controls()

    def _reviewed(self, result, snapshot):
        if not self._idle() or self.snapshot is not snapshot:
            return
        if type(result) is not RuntimeSelection:
            raise ValueError('The audio review is no longer current. Choose the component again.')
        self.reviewed = None
        self.details.ChangeValue(self._details(result))
        if self._idle() and self.snapshot is snapshot:
            self.reviewed = result
            self.report('Verified. Choose Save reviewed choice to use this component. Nothing has been executed.')
        self.controls()

    def _inspect(self, directory):
        snapshot = self.snapshot
        if not self._idle() or snapshot is None:
            return
        self.reviewed = None
        self.session.submit(self._text('Verifying the complete local audio component'),
            lambda: self.store.inspect(directory, cancelled=self.session.stopped),
            lambda result: self._reviewed(result, snapshot), kind='review')

    def choose(self, event=None):
        if not self._idle() or self.snapshot is None:
            return
        snapshot, generation = self.snapshot, self.session.generation
        picker = self.wx.FileDialog(self.dialog, self._text('Choose ffmpeg.exe from the prepared runtime folder'),
            wildcard=self._text('FFmpeg executable (ffmpeg.exe)|ffmpeg.exe'),
            style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST)
        try:
            if (picker.ShowModal() == self.wx.ID_OK and self._idle()
                    and self.snapshot is snapshot and self.session.generation == generation):
                path = Path(picker.GetPath())
                if not self._idle() or self.snapshot is not snapshot or self.session.generation != generation:
                    return
                if path.name.casefold() != 'ffmpeg.exe':
                    raise ValueError('Choose ffmpeg.exe, with its companion files in the same prepared folder.')
                self._inspect(path.parent)
        except Exception as error:
            self.report(_error_text(error))
        finally:
            picker.Destroy()

    def review(self, event=None):
        if self._idle() and self.snapshot is not None and self.snapshot.selection is not None:
            self._inspect(Path(self.snapshot.selection.directory))

    def save(self, event=None):
        if not self._idle() or self.reviewed is None or self.snapshot is None:
            return
        reviewed, snapshot = self.reviewed, self.snapshot
        def saved(_):
            self.refresh()
            self.report('Saved. New reader, book audio and Audio Studio operations can use this component without command-line settings.')
        self.session.submit(self._text('Saving the verified local audio choice'),
            lambda: self.store.activate(reviewed, expected_sha256=snapshot.sha256,
                                       cancelled=self.session.stopped), saved, kind='configure')

    def forget(self, event=None):
        if not self._idle() or self.snapshot is None or self.snapshot.sha256 is None:
            return
        snapshot, generation = self.snapshot, self.session.generation
        confirm = self.wx.MessageDialog(self.dialog,
            self._text('Forget the saved local audio choice? Runtime files, books and audio exports will remain unchanged.'),
            self._text('Forget local audio choice'), self.wx.YES_NO | self.wx.NO_DEFAULT | self.wx.ICON_QUESTION)
        try:
            if (confirm.ShowModal() != self.wx.ID_YES or not self._idle()
                    or self.snapshot is not snapshot or self.session.generation != generation):
                return
            def forgotten(_):
                self.refresh()
                self.report('Saved choice forgotten. The prepared files remain available for a later explicit selection.')
            self.session.submit(self._text('Forgetting the saved local audio choice'),
                lambda: self.store.forget(expected_sha256=snapshot.sha256,
                                         cancelled=self.session.stopped), forgotten, kind='configure')
        except Exception as error:
            self.report(_error_text(error))
        finally:
            confirm.Destroy()

    def stop(self, event=None):
        self.session.stop()

    def close(self, event=None):
        finished = self.session.request_close()
        if not finished and event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
            event.Veto()

    def _finish_close(self):
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self):
        try:
            return self.dialog.ShowModal()
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def show_local_audio_settings(frame, *, parent=None):
    return LocalAudioSettingsDialog(frame, parent=parent).show()
