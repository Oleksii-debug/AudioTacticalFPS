"""Source-only native Windows handoff from saved connections to translation.

Use the real dialogs, native controls, profile store and outer wx event loop.
Only synthetic profiles are created. No transport is allowed and no provider,
installed application, physical keyboard or screen-reader result is claimed.
"""
import argparse
from dataclasses import replace
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
import traceback
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = ROOT.parent
SOURCE = ROOT / 'src'
LIBRARY_CHANGED = 'The selected library changed. Reopen translation before reviewing a request.'
SCENARIOS = ('unchanged', 'changed', 'removed', 'library_changed')


def git(*args):
    return subprocess.check_output(['git', '-C', str(REPOSITORY), *args], text=True).strip()


def source_identity(expected):
    revision = git('rev-parse', 'HEAD')
    if revision != expected:
        raise ValueError('The checked-out revision does not match the requested source commit.')
    git('diff', '--exit-code', 'HEAD', '--', 'carr-library/src',
        'carr-library/scripts/windows_provider_handoff_smoke.py')
    if list(importlib.metadata.distributions(name='universal-research-library')):
        raise ValueError('The source qualification requires the application not be installed.')
    return {'commit': revision, 'source_tree': git('rev-parse', 'HEAD:carr-library/src'),
            'probe_sha256': sha256(Path(__file__).read_bytes()).hexdigest()}


def module_identity():
    loaded = {}
    for name, module in tuple(sys.modules.items()):
        if name != 'carr_library' and not name.startswith('carr_library.'):
            continue
        filename = getattr(module, '__file__', None)
        if filename is None:
            paths = [Path(path).resolve(strict=True) for path in getattr(module, '__path__', ())]
            if not paths or any(not path.is_relative_to(SOURCE / 'carr_library') for path in paths):
                raise ValueError('An application namespace is outside the selected source: ' + name)
            loaded[name] = {'namespace_paths': [path.relative_to(REPOSITORY).as_posix() for path in paths]}
            continue
        path = Path(filename).resolve(strict=True)
        if not path.is_relative_to(SOURCE):
            raise ValueError('An application module was imported outside the selected source: ' + name)
        loaded[name] = {'path': path.relative_to(REPOSITORY).as_posix(),
                        'sha256': sha256(path.read_bytes()).hexdigest()}
    if not loaded:
        raise ValueError('No application source was loaded.')
    return loaded


def native_cases(wx, directory, receipt):
    from carr_library import providers
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation_qwen import MODEL
    from carr_library.ui import api_connections
    from carr_library.ui.api_connection_labels import UK as API_UK
    from carr_library.ui.studio_dialog_language import accessible_caption
    from carr_library.ui.translation_labels import UK as TRANSLATION_UK

    class Probe:
        def __init__(self):
            self.pending = [(language, scenario) for language in ('en', 'uk') for scenario in SCENARIOS]
            self.results, self.failures = [], []
            self.host = self.timer = None
            self.stage = 'waiting'
            self.settings_returned = True
            self.keepalive = wx.Frame(None, title='Owned source-only provider handoff probe')
            self.keepalive.Show()

        def label(self, value, *, translation=False):
            labels = TRANSLATION_UK if translation else API_UK
            return labels.get(value, value) if self.language == 'uk' else value

        def dialogs(self):
            return [window for window in wx.GetTopLevelWindows()
                    if isinstance(window, wx.Dialog) and window.GetParent() == self.host]

        def click(self, dialog, caption, *, translation=False):
            name = accessible_caption(self.label(caption, translation=translation))
            button = wx.FindWindowByName(name, dialog)
            if not isinstance(button, wx.Button) or not button.IsEnabled():
                raise AssertionError('The expected native button is unavailable: ' + name)
            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
            event.SetEventObject(button)
            if not button.GetEventHandler().ProcessEvent(event):
                raise AssertionError('The native button event did not reach its production handler.')

        def fail(self, error):
            self.failures.append(type(error).__name__ + ': ' + str(error))
            receipt.setdefault('failures', []).append({
                'language': getattr(self, 'language', None),
                'scenario': getattr(self, 'scenario', None), 'stage': self.stage,
                'events': list(getattr(self, 'events', ())),
                'reports': list(getattr(self, 'reports', ())),
                'traceback': ''.join(traceback.format_exception(error))})
            self.stage = 'failed'
            if self.host:
                self.host._closing = True
            if self.timer is None or not self.timer.IsRunning():
                self.timer = wx.CallLater(40, self.tick)

        def stop(self):
            # wx.Frame.Destroy schedules deletion. Keep the outer loop alive
            # until its owned windows have actually disappeared.
            if wx.GetTopLevelWindows():
                if monotonic() >= self.deadline:
                    self.failures.append('Native window destruction did not settle.')
                    app.ExitMainLoop()
                else:
                    self.timer = wx.CallLater(40, self.stop)
                return
            app.ExitMainLoop()

        def begin(self):
            if not self.pending:
                self.deadline = monotonic() + 5
                self.keepalive.Destroy()
                self.timer = wx.CallLater(40, self.stop)
                return
            self.language, self.scenario = self.pending.pop(0)
            self.path = directory / (self.language + '-' + self.scenario)
            self.host = wx.Frame(self.keepalive, title='Owned native connection handoff')
            self.host.library = LibraryApp(self.path)
            self.host.ui_language = self.language
            self.host.working = self.host._closing = False
            self.host.cancel_event = Event()
            self.reports, self.events, self.jobs = [], [], []
            self.host.report = lambda value: self.reports.append(str(value))
            def refuse_job(*args, **kwargs):
                self.jobs.append(str(args[0]) if args else 'unnamed')
                raise AssertionError('Opening a translation workspace must not start a job.')
            self.host.run_job = refuse_job
            self.store = providers.ProfileStore(self.path / 'api-connections.json')
            first = providers.ProviderProfile('first-remote', 'First remote; not selected',
                'google-translation-v2', providers.GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',))
            self.selected = providers.ProviderProfile('chosen-local', 'Обраний {name} & Qwen — Ångström',
                providers.QWEN_TRANSLATION_PROVIDER, 'http://127.0.0.1:55123', MODEL,
                ('translation',), local=True)
            self.store.save(first)
            self.store.save(self.selected)
            self.original = self.store.path.read_bytes()
            self.expected_profiles = self.original
            self.settings_returned = False
            self.stage = 'settings'
            self.deadline = monotonic() + 20
            self.host.Show()
            self.timer = wx.CallLater(40, self.tick)
            try:
                api_connections.show_api_connections(self.host)
                self.settings_returned = True
                self.events.append('connections_returned_after_modal_destroy')
            except BaseException as error:
                self.settings_returned = True
                self.fail(error)

        def tick(self):
            # Retain this timer and schedule before dispatch into any nested loop.
            self.timer = wx.CallLater(40, self.tick)
            try:
                if self.stage == 'failed':
                    for dialog in self.dialogs():
                        if dialog.IsModal():
                            dialog.EndModal(wx.ID_CANCEL)
                            return
                    if self.settings_returned:
                        self.timer.Stop()
                        if self.host:
                            self.host.Destroy()
                        self.keepalive.Destroy()
                        self.deadline = monotonic() + 5
                        self.timer = wx.CallLater(40, self.stop)
                    return
                if monotonic() >= self.deadline:
                    raise TimeoutError('Native handoff did not settle within 20 seconds.')
                dialogs = self.dialogs()
                if self.stage == 'settings':
                    settings = next((dialog for dialog in dialogs
                        if dialog.GetName() == self.label('AI and API connections')
                        and dialog.IsModal() and dialog.IsShown()), None)
                    if settings is None:
                        return
                    rows = wx.FindWindowByName(self.label('Saved provider accounts'), settings)
                    assert isinstance(rows, wx.ListBox) and rows.GetCount() == 2
                    rows.SetSelection(1)
                    event = wx.CommandEvent(wx.EVT_LISTBOX.typeId, rows.GetId())
                    event.SetEventObject(rows)
                    event.SetInt(1)
                    assert rows.GetEventHandler().ProcessEvent(event)
                    assert rows.GetSelection() == 1 and rows.GetString(1).startswith(self.selected.name + ': ')
                    status = wx.FindWindowByName(self.label('Connection status'), settings)
                    assert status.GetValue().startswith(self.selected.name + '\n')
                    self.stage = 'handoff'
                    self.events.append('second_native_profile_selected')
                    self.click(settings, 'Run a re&viewed task')
                    self.events.append('production_run_handler_returned')
                    # wxMSW retains IsModal() until ShowModal unwinds. EndModal
                    # hides the window and sets the return code immediately;
                    # actual destruction is checked before observing translation.
                    # wxWidgets v3.2.8: src/msw/dialog.cpp and include/wx/msw/dialog.h.
                    assert not settings.IsShown(), 'EndModal did not hide the connections window.'
                    assert settings.GetReturnCode() == wx.ID_OK, 'The connections task was not accepted.'
                    # These writes happen after EndModal but before queued CallAfter.
                    if self.scenario == 'changed':
                        self.store.save(replace(self.selected, endpoint='http://127.0.0.1:55124'))
                    elif self.scenario == 'removed':
                        self.store.remove(self.selected.id)
                    elif self.scenario == 'library_changed':
                        self.host.library = LibraryApp(directory / (self.language + '-replacement'))
                    self.expected_profiles = self.store.path.read_bytes()
                    self.events.append('deferred_profile_state_' + self.scenario)
                    return
                if self.stage == 'handoff':
                    workspace = next((dialog for dialog in dialogs
                        if dialog.GetName() == self.label('Translation workspace', translation=True)
                        and dialog.IsModal() and dialog.IsShown()), None)
                    if self.scenario != 'unchanged':
                        assert workspace is None, 'A stale connection unexpectedly opened translation.'
                        if not self.reports:
                            return
                        assert self.settings_returned and not dialogs
                        message = (LIBRARY_CHANGED if self.scenario == 'library_changed'
                                   else api_connections.TRANSLATION_CONNECTION_CHANGED)
                        assert self.reports == [self.label(message)]
                        self.events.append('localized_stale_handoff_refused')
                        self.stage = 'closed'
                    else:
                        if workspace is None:
                            assert not self.reports, self.reports
                            return
                        assert self.settings_returned
                        assert len(dialogs) == 1, 'The connections modal still exists during translation.'
                        chooser = wx.FindWindowByName(accessible_caption(self.label(
                            'Translation &connection; Google Basic, Advanced or local', translation=True)), workspace)
                        assert isinstance(chooser, wx.Choice) and chooser.GetCount() == 2
                        assert chooser.GetSelection() == 1
                        assert chooser.GetStringSelection() == self.selected.name + ' — ' + self.selected.provider
                        budget = wx.FindWindowByName(self.label(
                            'Maximum approved reservation in USD; no default price', translation=True), workspace)
                        assert isinstance(budget, wx.TextCtrl) and budget.GetValue() == '0' and not budget.IsEnabled()
                        assert workspace.GetEscapeId() == wx.ID_CLOSE
                        self.events.append('translation_native_choice_matches_selected_profile')
                        self.stage = 'closed'
                        self.click(workspace, 'Cl&ose', translation=True)
                    return
                if self.stage == 'closed' and not dialogs:
                    assert self.store.path.read_bytes() == self.expected_profiles
                    assert not self.jobs
                    ledger = self.path / 'api-operations.sqlite'
                    if self.scenario == 'unchanged':
                        assert ledger.is_file() and not self.reports
                        with sqlite3.connect(ledger) as connection:
                            assert connection.execute('SELECT COUNT(*) FROM operation').fetchone() == (0,)
                            assert connection.execute('SELECT COUNT(*) FROM translation_receipt').fetchone() == (0,)
                    else:
                        assert not ledger.exists()
                    self.results.append({'language': self.language, 'scenario': self.scenario,
                        'status': 'PASS', 'events': self.events, 'localized_reports': self.reports,
                        'selected_profile_id': self.selected.id,
                        'selected_profile_fingerprint': self.selected.fingerprint,
                        'selected_native_row': 1, 'background_jobs': len(self.jobs),
                        'profiles_unchanged_after_deferred_handoff': True})
                    self.timer.Stop()
                    self.host.Destroy()
                    self.host = None
                    wx.CallAfter(self.begin)
            except BaseException as error:
                self.fail(error)

    class App(wx.App):
        def OnExceptionInMainLoop(self):
            probe.fail(sys.exception())
            return True

    app = App(False)
    app.SetExitOnFrameDelete(False)
    probe = Probe()
    receipt['cases'] = probe.results
    try:
        with patch.object(providers.DirectTransport, 'get', side_effect=AssertionError(
                'A settings handoff must not query a provider.')) as get, \
             patch.object(providers.DirectTransport, 'post', side_effect=AssertionError(
                'A settings handoff must not send text to a provider.')) as post:
            wx.CallAfter(probe.begin)
            app.MainLoop()
            if probe.failures:
                raise RuntimeError('; '.join(probe.failures))
            assert len(probe.results) == 2 * len(SCENARIOS) and not probe.pending
            assert not get.called and not post.called
            assert not wx.GetTopLevelWindows(), 'Owned native windows remain after handoff completion.'
        return probe.results
    finally:
        if probe.timer:
            probe.timer.Stop()
        app.Destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    receipt = {'schema': 'carr-native-selected-provider-handoff/1', 'status': 'FAIL',
        'platform': platform.platform(), 'input_method': 'programmatic native selection and button events',
        'application_build': 'NOT_RUN', 'application_installation': 'NOT_RUN',
        'actual_model_inference': 'NOT_RUN', 'paid_provider': 'NOT_RUN',
        'physical_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN'}
    try:
        if sys.platform != 'win32':
            raise RuntimeError('Actual Windows wx controls are required for this native qualification.')
        receipt['source'] = source_identity(args.source_commit)
        sys.path[:0] = [str(SOURCE), str(ROOT)]
        import wx
        receipt['wx'] = wx.version()
        with TemporaryDirectory(prefix='carr-native-provider-handoff-') as folder:
            native_cases(wx, Path(folder).resolve(), receipt)
        receipt['modules'] = module_identity()
        assert source_identity(args.source_commit) == receipt['source']
        receipt.update(status='PASS', provider_transport_attempts=0)
    except Exception as error:
        receipt['error'] = type(error).__name__ + ': ' + str(error)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if receipt['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
