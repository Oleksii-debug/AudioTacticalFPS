"""Native, explicit local SAPI 4 discovery and real-PCM registration.

The existing supervised session owns Stop and close. This dialog never installs
a voice or imports a runtime from a document; the owner selects an already
licensed local installation and reviews its terms before loading its COM code.
"""
from pathlib import Path
import re
from uuid import uuid4

from ..audio.sapi4 import discover, license_review, prepare_profile
from ..audio.jobs import checked_directory
from ..runtime_settings import EngineProfileStore
from .engine_settings_labels import engine_translator, engine_status
from .studio_dialog_language import accessible_caption
from .transcription_dialog import TranscriptionSession, _error_text


class SAPI4SetupDialog:
    def __init__(self, frame, *, parent=None, store=None):
        import wx
        self.wx, self.frame = wx, frame
        self.t = engine_translator(frame)
        self.store = store or EngineProfileStore(frame.library.root)
        self.modes, self.license_sha256 = (), None
        self.dialog = wx.Dialog(parent or frame, title=self.t('Review installed SAPI 4'),
                                size=(850, 850), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        try:
            self.dialog.SetName(self.t('Review installed SAPI 4'))
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter,
                changed=self.controls, report=self.report, close=self._finish_close)
            for key, handler in (('folder', self.choose_folder), ('license', self.choose_license),
                                 ('discover', self.discover), ('verify', self.verify),
                                 ('stop', lambda event: self.session.stop()), ('close', self.close)):
                self.buttons[key].Bind(wx.EVT_BUTTON, handler)
            self.accept.Bind(wx.EVT_CHECKBOX, lambda event: self.controls())
            self.voices.Bind(wx.EVT_LISTBOX, self.selected)
            self.dialog.Bind(wx.EVT_CLOSE, self.close)
            self.controls()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _button(self, key, label, layout):
        wx = self.wx
        button = wx.Button(self.dialog, id=wx.ID_CLOSE if key == 'close' else wx.ID_ANY, label=self.t(label))
        button.SetName(accessible_caption(self.t(label)).replace('...', ''))
        self.buttons[key] = button
        layout.Add(button, 0, wx.ALL, 4)
        return button

    def _text(self, label, layout, *, readonly=False, multiline=False, height=-1):
        wx = self.wx
        # Visible labels precede their native controls for MSAA/NVDA focus names.
        layout.Add(wx.StaticText(self.dialog, label=self.t(label)), 0, wx.ALL, 4)
        style = (wx.TE_READONLY if readonly else 0) | (wx.TE_MULTILINE if multiline else 0)
        value = wx.TextCtrl(self.dialog, style=style, size=(-1, height))
        value.SetName(accessible_caption(self.t(label)))
        layout.Add(value, 1 if multiline else 0, wx.EXPAND | wx.ALL, 4)
        return value

    def _build(self):
        wx = self.wx
        self.buttons = {}
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(self.dialog, label=self.t(
            'Only a separately licensed, already installed SAPI 4 voice can be verified here. '
            'Discovery loads installed 32-bit providers. No engine is downloaded or substituted.')), 0, wx.EXPAND | wx.ALL, 6)
        layout.Add(wx.StaticText(self.dialog, label=self.t(
            'Select the installed voice folder containing its driver and data. Some legacy providers do not report '
            'this location; use the folder chosen in their installer. A separate license text file is optional.')),
            0, wx.EXPAND | wx.ALL, 6)
        self.folder = self._text('Installed voice &folder', layout, readonly=True)
        self._button('folder', 'Choose voice folder...', layout)
        self.license_path = self._text('Optional voice license document', layout, readonly=True)
        self._button('license', 'Choose and read license...', layout)
        self.license_text = self._text('Selected license text', layout, readonly=True, multiline=True, height=110)
        consent_caption = self.t(
            'I reviewed these terms and have permission for direct application synthesis and WAV export.')
        self.accept = wx.CheckBox(self.dialog, label=consent_caption)
        self.accept.SetName(accessible_caption(consent_caption))
        layout.Add(self.accept, 0, wx.EXPAND | wx.ALL, 6)
        self._button('discover', '&Discover installed SAPI 4 voices', layout)
        layout.Add(wx.StaticText(self.dialog, label=self.t('Choose the exact voice and language')), 0, wx.ALL, 4)
        self.voices = wx.ListBox(self.dialog, style=wx.LB_SINGLE, size=(-1, 95))
        self.voices.SetName(self.t('Installed SAPI 4 voices, languages and ModeIDs'))
        layout.Add(self.voices, 0, wx.EXPAND | wx.ALL, 4)
        self.name = self._text('Local profile &name', layout)
        self.name.SetMaxLength(128)
        self.sample = self._text('Test text in the selected voice language', layout, multiline=True, height=65)
        self.sample.SetMaxLength(8000)
        self.status = self._text('SAPI 4 verification progress and result', layout, readonly=True, multiline=True, height=85)
        row = wx.WrapSizer(wx.HORIZONTAL)
        self._button('verify', '&Verify PCM and register selected voice', row)
        self._button('stop', '&Stop verification', row)
        self._button('close', '&Close', row)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 4)
        self.dialog.SetSizer(layout)
        self.dialog.SetEscapeId(wx.ID_CLOSE)

    def idle(self):
        return not self.session.busy and not self.session.close_requested and self.session.current()

    def report(self, text):
        if self.session.current():
            value = str(text)
            reason, marker, code = value.rpartition(' HRESULT ')
            if marker and re.fullmatch(r'[0-9A-F]{8}\.', code):
                value = engine_status(self.t, reason) + marker + code
            else:
                value = engine_status(self.t, value)
            self.status.ChangeValue(value)
            self.status.SetInsertionPoint(0)

    def controls(self):
        if self.session.closed:
            return
        idle = self.idle()
        selected = 0 <= self.voices.GetSelection() < len(self.modes)
        ready = bool(self.folder.GetValue() and self.accept.GetValue())
        for key in ('folder', 'license'):
            self.buttons[key].Enable(idle)
        self.buttons['discover'].Enable(idle and ready)
        self.buttons['verify'].Enable(idle and ready and selected)
        self.buttons['stop'].Enable(self.session.busy and not self.session.cancel.is_set())
        for control in (self.accept, self.voices, self.name, self.sample):
            control.Enable(idle)

    def _invalidate(self):
        self.modes = ()
        self.voices.SetItems([])
        self.voices.SetSelection(-1)
        self.accept.SetValue(False)
        self.controls()

    def choose_folder(self, event=None):
        if not self.idle():
            return
        picker = self.wx.DirDialog(self.dialog, self.t('Choose the installed SAPI 4 voice folder'),
                                   style=self.wx.DD_DEFAULT_STYLE | self.wx.DD_DIR_MUST_EXIST)
        try:
            if picker.ShowModal() == self.wx.ID_OK and self.idle():
                self.folder.ChangeValue(str(checked_directory(picker.GetPath())))
                self._invalidate()
        except Exception as error:
            self.report(_error_text(error))
        finally:
            picker.Destroy()

    def choose_license(self, event=None):
        if not self.idle():
            return
        picker = self.wx.FileDialog(self.dialog, self.t('Choose the installed voice license text'),
            wildcard=self.t('License text (*.txt;*.rtf;*.md)|*.txt;*.rtf;*.md|All files (*.*)|*.*'),
            style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST)
        try:
            if picker.ShowModal() == self.wx.ID_OK and self.idle():
                path = picker.GetPath()
                text, record = license_review(path)
                if not self.idle():
                    return
                self.license_path.ChangeValue(record['path'])
                self.license_sha256 = record['sha256']
                self.license_text.ChangeValue(text)
                self._invalidate()
        except Exception as error:
            self.report(_error_text(error))
        finally:
            picker.Destroy()

    def discover(self, event=None):
        if not self.idle() or not self.accept.GetValue() or not self.folder.GetValue():
            return
        self.modes = ()
        self.voices.SetItems([])
        self.voices.SetSelection(-1)
        def found(modes):
            self.modes = modes
            self.voices.SetItems([row['name'] + ' — ' + row['language'] + ' — ' + row['mode_id'] for row in modes])
            self.voices.SetSelection(-1)
            self.report(self.t('Choose one voice, enter matching-language test text, then verify its PCM before registration.'))
            self.controls()
        self.session.submit(self.t('Discovering installed 32-bit SAPI 4 voices'),
            lambda: discover(consent=True, cancelled=self.session.stopped), found, kind='review')

    def selected(self, event=None):
        if not self.idle():
            return
        index = self.voices.GetSelection()
        if 0 <= index < len(self.modes):
            self.name.ChangeValue(self.modes[index]['name'][:128])
            self.report(self.t('The selected ModeID and language are fixed; interface language does not change the voice.'))
        self.controls()

    def verify(self, event=None):
        if not self.idle() or not self.accept.GetValue():
            return
        index = self.voices.GetSelection()
        if not 0 <= index < len(self.modes):
            return
        mode = dict(self.modes[index])
        folder, license_path = self.folder.GetValue(), self.license_path.GetValue() or None
        text, name = self.sample.GetValue(), self.name.GetValue()
        license_sha256 = self.license_sha256
        if not text.strip() or not name.strip():
            self.report(self.t('Enter a profile name and nonempty test text in the selected voice language.'))
            return
        def work():
            from platformdirs import user_data_path
            parent = user_data_path('Universal Research Library', appauthor=False) / 'components' / 'sapi4'
            parent = checked_directory(parent, create=True)
            if parent.is_relative_to(self.store.library_root) or self.store.library_root.is_relative_to(parent):
                raise ValueError('SAPI 4 runtime reviews must remain outside the library.')
            manifest = prepare_profile(folder, license_path, mode, text, parent / uuid4().hex,
                                       accepted=True, license_sha256=license_sha256, cancelled=self.session.stopped)
            self.session.guard()
            reviewed = self.store.inspect(manifest, cancelled=self.session.stopped)
            return self.store.register(manifest, name=name, expected_sha256=reviewed.manifest.manifest_sha256,
                                       cancelled=self.session.stopped)
        def saved(profile):
            self.report(self.t('Verified and registered {name}. Close this window and refresh Studio or reader voices.',
                               name=profile.name))
            self.controls()
        self.session.submit(self.t('Verifying real SAPI 4 PCM and saving the local registration'), work, saved, kind='configure')

    def close(self, event=None):
        if not self.session.request_close() and event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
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


def show_sapi4_setup(frame, *, parent=None, store=None):
    return SAPI4SetupDialog(frame, parent=parent, store=store).show()
