
"""Native local-engine registration, using the shared supervised UI lifecycle."""
from ..runtime_settings import EngineProfileStore, MUSIC_ENGINES, profile_reference
from .transcription_dialog import TranscriptionSession, _error_text
from .engine_settings_labels import engine_translator, engine_status, reviewed_description
from .studio_dialog_language import accessible_caption


class EngineSettingsDialog:
    def __init__(self, frame, *, store=None, parent=None):
        import wx
        self.wx, self.frame = wx, frame
        self._translate = engine_translator(frame)
        self.store = store or EngineProfileStore(frame.library.root)
        self.reviewed, self.profiles = None, ()
        self.dialog = wx.Dialog(parent or frame, title=self._text('Local engine profiles'), size=(850, 700),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        try:
            self.dialog.SetName(self._text('Local engine registration and current asset verification'))
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter, changed=self.controls,
                report=self.report, close=self._finish_close)
            self._bind()
            self.refresh()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _text(self, message, **values):
        translate = getattr(self, '_translate', None)
        if translate is None:
            translate = engine_translator(getattr(self, 'frame', None))
        return translate(message, **values)

    def _build(self):
        wx, window = self.wx, self.dialog
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(window, label=self._text(
            'Choose an already installed, reviewed manifest. Registration stays on this computer; '
            'portable projects and backups cannot configure executables.')), 0, wx.EXPAND | wx.ALL, 6)
        # Native Windows providers derive these names from the preceding HWND.
        self.list_label = wx.StaticText(window, label=self._text('Saved local engine profiles and enabled state'))
        layout.Add(self.list_label, 0, wx.EXPAND | wx.ALL, 4)
        self.list = wx.ListBox(window, style=wx.LB_SINGLE, size=(-1, 140))
        self.list.SetName(self._text('Saved local engine profiles and enabled state'))
        layout.Add(self.list, 0, wx.EXPAND | wx.ALL, 5)
        self.name_label = wx.StaticText(window, label=self._text('Local profile &name'))
        layout.Add(self.name_label, 0, wx.ALL, 4)
        self.name = wx.TextCtrl(window)
        self.name.SetName(self._text('Local profile name'))
        self.name.SetMaxLength(128)
        layout.Add(self.name, 0, wx.EXPAND | wx.ALL, 4)
        self.details_label = wx.StaticText(window, label=self._text('Selected manifest identity, license and registration status'))
        layout.Add(self.details_label, 0, wx.EXPAND | wx.ALL, 4)
        self.details = wx.TextCtrl(window, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.details.SetName(self._text('Selected manifest identity, license and registration status'))
        layout.Add(self.details, 1, wx.EXPAND | wx.ALL, 5)
        self.status_label = wx.StaticText(window, label=self._text('Local engine operation progress and errors'))
        layout.Add(self.status_label, 0, wx.EXPAND | wx.ALL, 4)
        self.status = wx.TextCtrl(window, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 80))
        self.status.SetName(self._text('Local engine operation progress and errors'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 5)
        self.buttons = {}
        row = wx.WrapSizer(wx.HORIZONTAL)
        for key, label in (
            ('choose', 'Choose and &review manifest...'), ('register', '&Save reviewed registration'),
            ('review', 'Rechec&k selected profile'), ('toggle', '&Enable or disable selected'),
            ('remove', 'Remove re&gistration'), ('refresh', 'Re&fresh list'),
            ('references', 'Managed &voice references...'), ('sapi4', 'Review installed SAPI &4...'), ('close', '&Close')):
            label = self._text(label)
            button = wx.Button(window, id=wx.ID_CLOSE if key == 'close' else wx.ID_ANY, label=label)
            button.SetName(accessible_caption(label).replace('...', ''))
            self.buttons[key] = button
            row.Add(button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        window.SetSizer(layout)
        window.SetEscapeId(wx.ID_CLOSE)

    def _bind(self):
        for key, handler in dict(choose=self.choose, register=self.register, review=self.review,
                                 toggle=self.toggle, remove=self.remove, refresh=self.refresh,
                                 references=self.references, sapi4=self.sapi4, close=self.close).items():
            self.buttons[key].Bind(self.wx.EVT_BUTTON, handler)
        self.list.Bind(self.wx.EVT_LISTBOX, self.selected)
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)

    def _idle(self):
        return (not self.session.busy and not self.session.close_requested
                and self.session.current() and not getattr(self, '_projecting', False))

    def report(self, value):
        if self.session.current():
            self.status.ChangeValue(engine_status(self._text, value))
            self.status.SetInsertionPoint(0)

    def controls(self):
        if self.session.closed:
            return
        idle = self._idle()
        selected = 0 <= self.list.GetSelection() < len(self.profiles)
        states = [(self.list, idle), (self.name, idle)]
        states.extend((self.buttons[key], idle) for key in ('choose', 'refresh', 'references', 'sapi4'))
        states.append((self.buttons['register'], idle and self.reviewed is not None))
        states.extend((self.buttons[key], idle and selected) for key in ('review', 'toggle', 'remove'))
        losing_focus = any(not enabled and control.HasFocus() for control, enabled in states)
        for control, enabled in states:
            if enabled:
                control.Enable(True)
        if losing_focus:
            (self.list if idle else self.status).SetFocus()
        for control, enabled in states:
            if not enabled:
                control.Enable(False)

    def refresh(self, event=None):
        if not self._idle():
            return
        self._projecting = True
        self.reviewed, self.profiles = None, ()
        try:
            snapshot = self.store.snapshot()
            profiles = tuple(snapshot.profiles)
            labels = [row.name + ' — ' + row.engine + ' — ' +
                      self._text('enabled' if row.enabled else 'disabled') for row in profiles]
            if not self.session.current() or self.session.close_requested:
                return
            self.list.SetItems(labels)
            self.list.SetSelection(-1)
            self.name.ChangeValue('')
            self.details.ChangeValue('')
            if not self.session.current() or self.session.close_requested:
                return
            self.profiles = profiles
            self.report(self._text('Legacy executable declarations are preserved but inactive. Choose reviewed manifests to register locally.')
                        if snapshot.legacy else self._text(
                            '{count} local registrations. Current files are verified again before use.', count=len(self.profiles)))
        except Exception as exc:
            self.profiles = ()
            self.report(_error_text(exc))
        finally:
            self._projecting = False
            self.controls()

    def selected(self, event=None):
        if not self._idle():
            return
        self.reviewed = None
        self._projecting = True
        try:
            index = self.list.GetSelection()
            if 0 <= index < len(self.profiles):
                profile = self.profiles[index]
                detail = profile.name + '\n' + self._text(
                    'Engine: {engine}\nManifest: {path}\nSHA-256: {sha}\nState: {state}',
                    engine=profile.engine, path=profile.manifest_path, sha=profile.manifest_sha256,
                    state=self._text('enabled' if profile.enabled else 'disabled'))
                if profile.engine in MUSIC_ENGINES:
                    detail += '\n' + self._text('Structured-script reference: model_manifest={reference}',
                                               reference=profile_reference(profile))
                self.name.ChangeValue(profile.name)
                self.details.ChangeValue(detail)
            else:
                self.name.ChangeValue('')
                self.details.ChangeValue('')
        except Exception as exc:
            self.profiles = ()
            self.report(_error_text(exc))
        finally:
            self._projecting = False
            self.controls()

    def _reviewed(self, reviewed, *, name=None):
        if not self._idle():
            return
        self.reviewed = None
        self._projecting = True
        try:
            self.list.SetSelection(-1)
            self.name.ChangeValue((reviewed.manifest.model_id if name is None else name)[:128])
            self.details.ChangeValue(str(reviewed.manifest.path) + '\n' + reviewed_description(self._text, reviewed))
            if self.session.current() and not self.session.close_requested:
                self.reviewed = reviewed
        except Exception:
            self.profiles = ()
            raise
        finally:
            self._projecting = False
            self.controls()
        if self.reviewed is reviewed:
            self.report('Review the captured identity and license, then Save reviewed registration. No engine has run.')

    def choose(self, event=None):
        if not self._idle():
            return
        generation, profiles, reviewed = self.session.generation, self.profiles, self.reviewed
        selection = self.list.GetSelection()
        def current_intent():
            return (self._idle() and self.session.generation == generation
                    and self.profiles is profiles and self.reviewed is reviewed
                    and self.list.GetSelection() == selection)
        picker = self.wx.FileDialog(self.dialog, self._text('Choose an installed local-model manifest'),
                                    wildcard=self._text('JSON manifest (*.json)|*.json'),
                                    style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST)
        try:
            if picker.ShowModal() == self.wx.ID_OK and current_intent():
                path = picker.GetPath()
                if not current_intent():
                    return
                self.reviewed = None
                self.controls()
                if (not self._idle() or self.session.generation != generation
                        or self.profiles is not profiles or self.reviewed is not None
                        or self.list.GetSelection() != selection):
                    return
                self.session.submit(self._text('Verifying installed local engine files'),
                    lambda: self.store.inspect(path, cancelled=self.session.stopped), self._reviewed, kind='review')
        except Exception as exc:
            self.report(_error_text(exc))
        finally:
            picker.Destroy()

    def register(self, event=None):
        if not self._idle() or self.reviewed is None:
            return
        reviewed, name = self.reviewed, self.name.GetValue()
        if not self._idle() or self.reviewed is not reviewed:
            return
        def saved(profile):
            self.reviewed = None
            self.refresh()
            if profile.engine in MUSIC_ENGINES:
                self.report(self._text(
                    'Registered {name}. To generate music, open Audio Studio > Production > Generate local audio, choose Music and the matching engine, then select this manifest: {path}',
                    name=profile.name, path=profile.manifest_path))
            else:
                self.report(self._text('Registered {name}. Reload Studio voices or choose this saved transcription runtime.', name=profile.name))
        self.session.submit(self._text('Saving reviewed local engine registration'),
            lambda: self.store.register(reviewed.manifest.path, name=name,
                expected_sha256=reviewed.manifest.manifest_sha256, cancelled=self.session.stopped),
            saved, kind='save')

    def _selected(self):
        if not self._idle():
            raise ValueError('Choose a saved local engine profile.')
        index = self.list.GetSelection()
        if not 0 <= index < len(self.profiles):
            raise ValueError('Choose a saved local engine profile.')
        return self.profiles[index]

    def review(self, event=None):
        try:
            profile = self._selected()
            self.session.submit(self._text('Rechecking selected engine assets'),
                lambda: self.store.review(profile.id, cancelled=self.session.stopped),
                lambda result: self._reviewed(result, name=profile.name), kind='review')
        except Exception as exc:
            self.report(_error_text(exc))

    def toggle(self, event=None):
        try:
            profile = self._selected()
            self.session.submit(self._text('Changing local engine availability'),
                lambda: self.store.set_enabled(profile.id, not profile.enabled, cancelled=self.session.stopped),
                lambda _: self.refresh(), kind='configure')
        except Exception as exc:
            self.report(_error_text(exc))

    def remove(self, event=None):
        try:
            profile = self._selected()
            self.session.submit(self._text('Removing local engine registration'),
                lambda: self.store.remove(profile.id), lambda _: self.refresh(), kind='configure')
        except Exception as exc:
            self.report(_error_text(exc))

    def references(self, event=None):
        if not self._idle():
            return
        from .voice_profiles import show_voice_profiles

        try:
            return show_voice_profiles(self.frame, parent=self.dialog)
        except Exception as exc:
            self.report(_error_text(exc))

    def sapi4(self, event=None):
        if not self._idle():
            return
        from .sapi4_setup import show_sapi4_setup

        try:
            show_sapi4_setup(self.frame, parent=self.dialog, store=self.store)
            if self._idle():
                self.refresh()
        except Exception as exc:
            self.report(_error_text(exc))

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


def show_engine_settings(frame, *, parent=None):
    return EngineSettingsDialog(frame, parent=parent).show()


def show_ukrainian_voice_setup(frame, event=None):
    import wx
    from ..installed_setup import open_ukrainian_voice_setup, SetupUnavailable

    if getattr(frame, '_closing', False):
        return
    translate = engine_translator(frame)
    if getattr(frame, 'working', False):
        frame.report(translate('Finish or stop the current operation before starting another.'))
        return
    try:
        open_ukrainian_voice_setup(wx.LaunchDefaultApplication)
    except SetupUnavailable as error:
        frame.report(translate(str(error)))
    else:
        frame.report(translate('Opening Ukrainian voice setup. Review its licenses and confirm there. '
            'After preparation, use Local engine profiles to review and save piper-manifest.json.'))



def _show_installed_command(frame, opener, message):
    import wx
    from ..installed_setup import SetupUnavailable

    if getattr(frame, '_closing', False):
        return
    translate = engine_translator(frame)
    if getattr(frame, 'working', False):
        frame.report(translate('Finish or stop the current operation before starting another.'))
        return
    try:
        opener(wx.LaunchDefaultApplication)
    except SetupUnavailable as error:
        frame.report(translate(str(error)))
    else:
        frame.report(translate(message))


def show_local_model_setup(frame, event=None):
    from ..installed_setup import open_local_model_setup

    return _show_installed_command(frame, open_local_model_setup,
        'Opening local model setup. Review the licenses and confirm the download in its window. Provider registration remains a separate choice.')


def show_local_model_start(frame, event=None):
    from ..installed_setup import open_local_model_start

    return _show_installed_command(frame, open_local_model_start,
        'Opening local model start. Select the prepared qwen-runtime.json and confirm there. Keep that window open while translating; close it to stop the server.')


def show_local_research_model_setup(frame, event=None):
    from ..installed_setup import open_local_research_model_setup

    return _show_installed_command(frame, open_local_research_model_setup,
        'Opening local research model setup. Review the licenses, choose a new folder and confirm the download there. Then add Local research (Qwen3) in AI and API connections.')


def show_local_research_model_start(frame, event=None):
    from ..installed_setup import open_local_research_model_start

    return _show_installed_command(frame, open_local_research_model_start,
        'Opening local research model start. Select the prepared research-model-runtime.json and confirm there. Keep its window open while using research answers; close it to stop the server.')


def show_local_audio_setup(frame, event=None):
    from ..installed_setup import open_local_audio_setup

    return _show_installed_command(frame, open_local_audio_setup,
        'Opening local audio setup. Review the licenses and confirm the download in its window. After preparation, choose ffmpeg.exe in Audio Studio > Production.')


def show_local_translator_setup(frame, event=None):
    from ..installed_setup import open_local_translator_setup

    return _show_installed_command(frame, open_local_translator_setup,
        'Opening local translator setup. Review the Hy-MT3 licenses, choose a new folder and confirm the download or original asset folder there. Provider registration remains a separate choice.')


def show_local_translator_start(frame, event=None):
    from ..installed_setup import open_local_translator_start

    return _show_installed_command(frame, open_local_translator_start,
        'Opening local translator start. Select local-translator-runtime.json and confirm there. Keep its window open, then add Local English/Ukrainian translator (Hy-MT3) in AI and API connections using the shown address.')


def show_cpu_voice_setup(frame, event=None):
    from ..installed_setup import open_cpu_voice_setup

    return _show_installed_command(frame, open_cpu_voice_setup,
        'Opening CPU voice setup. Confirm the model terms, choose the supplied CPU package and a new external folder. Then register your permitted reference and profile in Audio Studio.')


def install_engine_settings_actions(frame):
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    existing = getattr(frame, 'engine_settings_actions', None)
    if existing is not None:
        return existing
    menu = next((frame.menu_bar.GetMenu(index) for index in range(frame.menu_bar.GetMenuCount())
                 if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() == 'tools'), None)
    if menu is None:
        raise ValueError('Install the shared Tools menu before local engine settings.')
    action = lambda event=None: show_engine_settings(frame)
    item = menu.Append(wx.ID_ANY, 'Local engine &profiles...')
    frame.Bind(wx.EVT_MENU, action, item)
    register_menu_command(frame, CommandSpec('engines.local', 'Local engine profiles', 'main'), item)
    setup = menu.Append(wx.ID_ANY, 'Set up &Ukrainian voices...')
    frame.Bind(wx.EVT_MENU, lambda event: show_ukrainian_voice_setup(frame, event), setup)
    register_menu_command(frame, CommandSpec('engines.ukrainian_setup', 'Set up Ukrainian voices', 'main'), setup)
    for command, caption, label, handler in (
            ('engines.local_audio_setup', 'Set up local audio', 'Set up local &audio...', show_local_audio_setup),
            ('engines.local_model_setup', 'Set up local model', 'Set up local &model...', show_local_model_setup),
            ('engines.local_model_start', 'Start local model', 'Start local mo&del...', show_local_model_start),
            ('engines.research_model_setup', 'Set up local research model', 'Set up local research model...', show_local_research_model_setup),
            ('engines.research_model_start', 'Start local research model', 'Start local research model...', show_local_research_model_start),
            ('engines.local_translator_setup', 'Set up local translator', 'Set up local &translator...', show_local_translator_setup),
            ('engines.local_translator_start', 'Start local translator', 'Start local trans&lator...', show_local_translator_start),
            ('engines.cpu_voice_setup', 'Set up CPU voice cloning', 'Set up CPU &voice cloning...', show_cpu_voice_setup)):
        item = menu.Append(wx.ID_ANY, label)
        frame.Bind(wx.EVT_MENU, lambda event, handler=handler: handler(frame, event), item)
        register_menu_command(frame, CommandSpec(command, caption, 'main'), item)
    frame.engine_settings_actions = action
    return action
