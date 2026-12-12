"""Actual native wx translation flow with synthetic HTTP/vault boundaries only.

Run from an installed wheel on Windows. This proves native controls, worker
completion, review/approval wiring and real derivative files; it does not call
Google, claim translation quality, test a real account, or claim NVDA coverage.
"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from types import SimpleNamespace



def check_api_profile_locales(parent, wx, *, controlled_failure=False):
    """Real native profile entry, with synthetic values and transport forbidden."""
    from unittest.mock import patch
    from carr_library import providers
    from carr_library.ui import api_connections
    from carr_library.ui.api_connection_labels import UK
    from carr_library.ui.studio_dialog_language import accessible_caption

    source_root = Path(__file__).resolve().parents[1] / 'src'
    module = Path(api_connections.__file__).resolve()
    if module.is_relative_to(source_root):
        raise RuntimeError('Native connection settings must come from the installed wheel.')
    results = []
    for language in ('en', 'uk'):
        for provider_index, provider, model in (
            (4, 'libretranslate-local', 'Власна {model} & runtime'),
            (5, 'qwen-local-translation', 'qwen2.5-7b-instruct-q4_k_m'),
            (6, 'libretranslate-local', 'hy-mt3-7b-q8_0-llama-cpu-1'),
        ):
            with TemporaryDirectory(prefix='carr-native-api-locales-') as folder:
                root = Path(folder).resolve()
                host = wx.Frame(parent, title='Owned native connection settings probe')
                host.library = SimpleNamespace(root=root)
                host.ui_language = language
                host.Show()
                label = lambda value: UK.get(value, value) if language == 'uk' else value
                name = 'Власний {name} & профіль — Ångström'
                endpoint = 'http://127.0.0.1:55123'
                deadline = monotonic() + 30
                phase, active, timer, errors = [0], [True], [None], []
                cleanup_timers = []
                checked = {}
                def owned_dialogs():
                    rows = []
                    for window in wx.GetTopLevelWindows():
                        if not isinstance(window, wx.Dialog):
                            continue
                        ancestor, seen = window.GetParent(), set()
                        while ancestor is not None and id(ancestor) not in seen:
                            seen.add(id(ancestor))
                            if ancestor == host:
                                rows.append(window)
                                break
                            ancestor = ancestor.GetParent()
                    return rows
                def children(window):
                    for child in window.GetChildren():
                        yield child
                        yield from children(child)
                def modal_depth(window):
                    depth, ancestor = 0, window.GetParent()
                    while ancestor is not None:
                        depth += 1
                        ancestor = ancestor.GetParent()
                    return depth
                def close_owned_modals():
                    pending = [window for window in owned_dialogs() if window.IsModal()]
                    if not pending:
                        return
                    # An outer modal loop is suspended while its child is active.
                    # Unwind one innermost loop, then return to wx before the next.
                    max(pending, key=modal_depth).EndModal(wx.ID_CANCEL)
                    cleanup_timers.append(wx.CallLater(40, close_owned_modals))
                def click(dialog, caption):
                    button = wx.FindWindowByName(accessible_caption(label(caption)), dialog)
                    if not isinstance(button, wx.Button) or not button.IsEnabled():
                        raise AssertionError('Missing available native settings button: ' + caption)
                    event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
                    event.SetEventObject(button)
                    if not button.GetEventHandler().ProcessEvent(event):
                        raise AssertionError('Native settings button did not dispatch.')
                def drive():
                    if not active[0]:
                        return
                    # Schedule before dispatch: Add opens nested real modal loops.
                    timer[0] = wx.CallLater(40, drive)
                    try:
                        if monotonic() >= deadline:
                            raise TimeoutError('Native connection settings exceeded30seconds.')
                        dialogs = owned_dialogs()
                        outer = next((w for w in dialogs if w.GetTitle() == label('AI and API connections')
                                      and w.IsModal() and w.IsShown()), None)
                        if outer is None:
                            return
                        if phase[0] == 0:
                            assert not (root / 'api-connections.json').exists(), 'Unexpected initial profiles'
                            profiles = wx.FindWindowByName(label('Saved provider accounts'), outer)
                            status = wx.FindWindowByName(label('Connection status'), outer)
                            assert isinstance(profiles, wx.ListBox) and isinstance(status, wx.TextCtrl), (
                                'Missing native profile list or status field')
                            assert outer.GetEscapeId() == wx.ID_CLOSE, 'Wrong native Escape target'
                            area = outer.GetScreenRect()
                            for caption in ('&Add profile', '&Edit profile', '&Remove profile and key',
                                            'E&xport profiles', 'Run a re&viewed task', 'Cl&ose'):
                                control = wx.FindWindowByName(accessible_caption(label(caption)), outer)
                                assert isinstance(control, wx.Button) and control.IsShownOnScreen(), (
                                    'Missing or invisible native button: ' + caption)
                                bounds = control.GetScreenRect()
                                assert (area.GetLeft() <= bounds.GetLeft() <= bounds.GetRight() <= area.GetRight()
                                        and area.GetTop() <= bounds.GetTop() <= bounds.GetBottom() <= area.GetBottom()), (
                                    'Native button outside dialog bounds: ' + caption)
                            profiles.SetFocus()
                            phase[0] = .5
                        elif phase[0] == .5:
                            profiles = wx.FindWindowByName(label('Saved provider accounts'), outer)
                            assert wx.Window.FindFocus() == profiles, 'Native profile list did not retain focus'
                            phase[0] = 1
                            click(outer, '&Add profile')
                        elif phase[0] == 1:
                            chooser = next((w for w in dialogs if isinstance(w, wx.SingleChoiceDialog)), None)
                            if chooser is None:
                                return
                            assert chooser.GetTitle() == label('Provider adapter'), 'Wrong native chooser title'
                            choices = next(w for w in children(chooser) if isinstance(w, wx.ListBox))
                            # Retain all ten existing adapters and append the reviewed
                            # local research adapter without shifting translation indices.
                            assert len(choices.GetItems()) == 11, (
                                'Expected all eleven provider choices: ' + repr(choices.GetItems()))
                            assert choices.GetString(10) == label('Local research (Qwen3)'), (
                                'Wrong localized research adapter at index 10')
                            assert ('Qwen' if provider_index == 5 else 'Hy-MT3' if provider_index == 6
                                    else 'LibreTranslate') in choices.GetString(provider_index), (
                                'Wrong adapter at preserved index: ' + str(provider_index))
                            if controlled_failure:
                                raise AssertionError('Controlled native chooser failure')
                            chooser.SetSelection(provider_index)
                            assert chooser.GetSelection() == provider_index
                            phase[0] = 2
                            chooser.EndModal(wx.ID_OK)
                        elif phase[0] in (2, 3, 4):
                            entry = next((w for w in dialogs if isinstance(w, wx.TextEntryDialog)), None)
                            if entry is None:
                                return
                            assert entry.GetTitle() == label('Connection profile')
                            if phase[0] == 2:
                                assert entry.GetValue() == (label('Local English/Ukrainian translator (Hy-MT3)')
                                                            if provider_index == 6 else '')
                                entry.SetValue(name)
                                phase[0] = 3
                            elif phase[0] == 3:
                                assert entry.GetValue() == ('http://127.0.0.1:18089' if provider_index == 5
                                                            else 'http://127.0.0.1:18090' if provider_index == 6
                                                            else 'http://127.0.0.1:5000')
                                entry.SetValue(endpoint)
                                phase[0] = 5 if provider_index in (5, 6) else 4
                            else:
                                assert entry.GetValue() == ''
                                entry.SetValue(model)
                                phase[0] = 5
                            entry.EndModal(wx.ID_OK)
                        elif phase[0] == 5:
                            if any(isinstance(w, (wx.SingleChoiceDialog, wx.TextEntryDialog)) for w in dialogs):
                                return
                            selected, = providers.ProfileStore(root / 'api-connections.json').profiles()
                            assert (selected.name, selected.provider, selected.endpoint, selected.model) == (
                                name, provider, endpoint, model)
                            assert selected.local and selected.capabilities == ('translation',)
                            assert selected.credential_ref is None
                            assert not (root / 'api-operations.sqlite').exists()
                            status = wx.FindWindowByName(label('Connection status'), outer).GetValue()
                            assert status.startswith(label('Profile saved. No credential test or generation request was sent.'))
                            checked.update(language=language, provider=provider, status='PASS',
                                provider_choice=provider_index, model=selected.model,
                                native_controls=True, native_controls_visible=True,
                                native_focus=True, exact_literal_profile=True,
                                profile_fingerprint=selected.fingerprint,
                                input_method='programmatic native choices, entries and button events',
                                network_requests=0, actual_model_inference='NOT_RUN', nvda='NOT_RUN')
                            phase[0] = 6
                            active[0] = False
                            timer[0].Stop()
                            click(outer, 'Cl&ose')
                    except BaseException as exc:
                        errors.append(type(exc).__name__ + ': ' + str(exc))
                        active[0] = False
                        timer[0].Stop()
                        cleanup_timers.append(wx.CallLater(40, close_owned_modals))
                timer[0] = wx.CallLater(40, drive)
                try:
                    with patch.object(providers.DirectTransport, 'get', side_effect=AssertionError(
                            'Opening or saving settings must not contact a model.')) as get, \
                         patch.object(providers.DirectTransport, 'post', side_effect=AssertionError(
                            'Opening or saving settings must not generate output.')) as post:
                        api_connections.show_api_connections(host)
                        assert not get.called and not post.called
                    if errors or phase[0] != 6:
                        wx.YieldIfNeeded()
                        assert not owned_dialogs(), 'Failed native profile owners must settle before propagation.'
                        raise RuntimeError('Native connection settings failed: ' + '; '.join(errors or ['incomplete flow']))
                    wx.YieldIfNeeded()
                    assert not owned_dialogs()
                    results.append(checked)
                finally:
                    active[0] = False
                    timer[0].Stop()
                    close_owned_modals()
                    for cleanup_timer in cleanup_timers:
                        cleanup_timer.Stop()
                    assert not owned_dialogs(), 'Native profile owners must settle before host destruction.'
                    host.Destroy()
    return {'schema': 'carr-native-api-profile-locales/1', 'status': 'PASS', 'cases': results,
            'installed_module': str(module), 'module_sha256': sha256(module.read_bytes()).hexdigest(),
            'actual_model_inference': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN'}

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--local', action='store_true', help='Exercise the local adapter using synthetic injected responses.')
    args = parser.parse_args()
    if sys.platform != 'win32':
        raise SystemExit('Native Windows execution is required; no simulated native PASS is produced.')
    import wx
    from carr_library import providers
    from carr_library.application import LibraryApp
    from carr_library.ui import translation_sources
    from carr_library.assistant.translation import TranslationService
    from carr_library.providers import (
        BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile, GOOGLE_TRANSLATION_ENDPOINT)
    from carr_library.reader.narration_text import NarrationDraft
    from carr_library.ui.translation_dialog import show_translation
    source_tree = Path(__file__).resolve().parents[1] / 'src'
    if Path(providers.__file__).resolve().is_relative_to(source_tree):
        raise RuntimeError('This native probe must import the installed wheel, not the checkout.')

    original = 'Public synthetic source. Український текст. No private book content.'
    requests, approvals, failures = [], [], []
    class Vault:
        def __init__(self):
            self.values = {}
        def put(self, reference, binding, secret):
            self.values[reference, binding] = secret
        def get(self, reference, binding):
            return self.values[reference, binding]
        def delete(self, reference, binding):
            self.values.pop((reference, binding), None)

    class Transport:
        def get(self, profile, route, headers, **kwargs):
            requests.append(('languages', route))
            if args.local:
                assert profile.local and not headers and route == '/languages'
                return json.dumps([
                    {'code': 'en', 'name': 'English', 'targets': ['uk']},
                    {'code': 'uk', 'name': 'Ukrainian', 'targets': []}]).encode()
            return json.dumps({'data': {'languages': [
                {'language': 'en', 'name': 'English'}, {'language': 'uk', 'name': 'Ukrainian'}]}}).encode()
        def post(self, profile, route, body, headers, **kwargs):
            selected = json.loads(body)
            if selected['q'] != original or selected.get('source') != 'en' or selected['target'] != 'uk':
                raise AssertionError('Native review did not bind the exact synthetic text and pair.')
            requests.append(('text', route))
            if args.local:
                assert profile.local and not headers and route == '/translate'
                assert set(selected) == {'q', 'source', 'target', 'format'} and selected['format'] == 'text'
                return json.dumps({'translatedText': 'Синтетичний переклад для перевірки інтерфейсу.'}).encode()
            return json.dumps({'data': {'translations': [{
                'translatedText': 'Синтетичний переклад для перевірки інтерфейсу.',
                'model': 'nmt'}]}}).encode()

    app = wx.App(False)
    with TemporaryDirectory(prefix='carr-native-translation-') as folder:
        root, exports = Path(folder).resolve() / 'library', Path(folder).resolve() / 'exports'
        root.mkdir()
        exports.mkdir()
        source_app = LibraryApp(root)
        workspace = source_app.create_workspace('Native retained source selection')
        book = source_app.add_text(workspace, 'Synthetic public source', original)
        source_file = source_app.assets.resolve(book['asset'])
        source_digest = sha256(source_file.read_bytes()).hexdigest()
        vault = Vault()
        profiles = ProfileStore(root / 'api-connections.json', vault)
        if args.local:
            profiles.save(ProviderProfile('native-local', 'Synthetic local translator',
                'libretranslate-local', 'http://127.0.0.1:55123', 'synthetic-native-models',
                ('translation',), local=True))
        else:
            profiles.save(ProviderProfile('native-google', 'Synthetic NMT account',
                'google-translation-v2', GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',)),
                secret='synthetic-native-key-not-a-real-credential')
        service = TranslationService(root, profiles=profiles,
            gateway=ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'), vault=vault, transport=Transport()))

        class Frame(wx.Frame):
            def __init__(self):
                super().__init__(None, title='Translation native probe host')
                self.library = source_app
                self.active = (workspace, None)
                self.busy = False
                self.working, self._closing = False, False
                self.cancel_event = Event()
                self.executor = ThreadPoolExecutor(max_workers=1)
            def run_job(self, label, operation, done=None, failed=None):
                if self.working or self._closing:
                    return False
                self.working = True
                self.cancel_event.clear()
                future = self.executor.submit(operation)
                def completed(task):
                    def apply():
                        self.working = False
                        if self._closing:
                            return
                        try:
                            result = task.result()
                            if done:
                                done(result)
                        except BaseException as exc:
                            if failed:
                                failed(exc)
                            failures.append(type(exc).__name__ + ': ' + str(exc))
                    wx.CallAfter(apply)
                future.add_done_callback(completed)
                return True

        frame = Frame()
        frame.Show()
        native_profile_ui = None
        try:
            if args.local:
                try:
                    check_api_profile_locales(frame, wx, controlled_failure=True)
                except RuntimeError as exc:
                    assert str(exc) == ('Native connection settings failed: AssertionError: '
                                        'Controlled native chooser failure')
                else:
                    raise AssertionError('The controlled nested-modal failure was not propagated.')
                native_profile_ui = check_api_profile_locales(frame, wx)
                native_profile_ui['controlled_nested_failure_cleanup'] = 'PASS'
        except BaseException:
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            raise
        native_message_box, native_dir_dialog = wx.MessageBox, wx.DirDialog
        def approve(message, title, *args, **kwargs):
            approvals.append(title)
            return wx.YES
        class ExportSelection:
            def __init__(self, *args, **kwargs):
                pass
            def ShowModal(self):
                return wx.ID_OK
            def GetPath(self):
                return str(exports)
            def Destroy(self):
                pass
        wx.MessageBox, wx.DirDialog = approve, ExportSelection
        deadline = monotonic() + 90
        phase, final = [0], {}
        timer = None
        source_timers, source_views = [], []
        native_source_selector = translation_sources.choose_translation_sources
        active, reported_phase = [True], [None]
        native_remote_mode_reviewed = [False]

        def child(dialog, name):
            found = wx.FindWindowByName(name, dialog)
            if found is None:
                raise AssertionError('Missing native named control: ' + name)
            return found

        def button(dialog, label):
            found = next((control for control in dialog.GetChildren() if isinstance(control, wx.Button)
                          and control.GetLabel().replace('&', '') == label), None)
            if found is None:
                raise AssertionError('Missing native translation button: ' + label)
            if not found.IsEnabled():
                raise AssertionError('Native translation button is not available: ' + label)
            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, found.GetId())
            event.SetEventObject(found)
            found.GetEventHandler().ProcessEvent(event)

        def selected_sources(frame, parent):
            def ready(view):
                source_views.append(view)
                submitted = [False]
                def choose():
                    if not view.alive:
                        return
                    try:
                        if monotonic() >= deadline:
                            raise TimeoutError('Native source selection exceeded its deadline.')
                        if view.busy or frame.working:
                            source_timers.append(wx.CallLater(25, choose))
                            return
                        if submitted[0]:
                            raise AssertionError('Native source capture returned without a completed selection.')
                        assert len(view.rows) == 1 and view.rows[0].edition_id == book['edition']
                        assert isinstance(view.books, wx.ListBox) and view.books.GetName()
                        view.books.SetSelection(0)
                        view.kind.SetSelection(0)
                        for key in ('add', 'prepare'):
                            action = view.buttons[key]
                            assert isinstance(action, wx.Button) and action.IsEnabled()
                            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, action.GetId())
                            event.SetEventObject(action)
                            assert action.GetEventHandler().ProcessEvent(event)
                        assert view.busy
                        submitted[0] = True
                        source_timers.append(wx.CallLater(25, choose))
                    except BaseException as exc:
                        failures.append(type(exc).__name__ + ': ' + str(exc))
                        view.close()
                source_timers.append(wx.CallLater(25, choose))
            return native_source_selector(frame, parent, on_ready=ready)

        translation_sources.choose_translation_sources = selected_sources

        def drive(event=None):
            nonlocal timer
            if not active[0]:
                return
            dialogs = [window for window in wx.GetTopLevelWindows()
                       if isinstance(window, wx.Dialog) and window.GetParent() is frame
                       and window.GetName() == 'Translation workspace'
                       and window.IsModal() and window.IsShown()]
            dialog = dialogs[0] if dialogs else None
            try:
                if failures:
                    raise AssertionError(failures[0])
                if monotonic() > deadline:
                    raise TimeoutError('Native translation probe exceeded its bounded wait.')
                if dialog is None:
                    return
                if phase[0] != reported_phase[0]:
                    print('Native translation phase:', phase[0], flush=True)
                    reported_phase[0] = phase[0]
                if phase[0] == 0:
                    assert not requests
                    assert child(dialog, 'Selected text; originals remain unchanged').GetValue() == original
                    button(dialog, 'Choose documents or chapters...')
                    assert len(source_views) == 1 and source_views[0].result is not None
                    assert source_views[0].result['documents'][0]['context']['source_anchor']['edition'] == book['edition']
                    assert not child(dialog, 'Selected text; originals remain unchanged').IsEditable()
                    if not args.local:
                        # The current product defaults to LOCAL_ONLY, including
                        # synthetic remote accounts. Exercise refusal first;
                        # choosing a mode must not itself grant any request.
                        button(dialog, 'Fetch languages')
                        assert not requests and not approvals, 'Default policy allowed remote discovery.'
                        assert 'Review the task network mode' in child(
                            dialog, 'Preview, language inventory and charge status').GetValue()
                        mode_errors = []
                        def choose_mode():
                            owned = [w for w in wx.GetTopLevelWindows()
                                     if isinstance(w, wx.Dialog) and w.GetParent() is dialog
                                     and w.IsModal()]
                            try:
                                assert len(owned) == 1 and isinstance(owned[0], wx.SingleChoiceDialog)
                                chooser = owned[0]
                                assert chooser.GetTitle() == 'Task network mode'
                                assert chooser.GetSelection() == 0, 'Expected LOCAL_ONLY default.'
                                chooser.SetSelection(1)
                                assert chooser.GetSelection() == 1
                                chooser.EndModal(wx.ID_OK)
                                native_remote_mode_reviewed[0] = True
                            except BaseException as exc:
                                mode_errors.append(repr(exc))
                                for modal in owned:
                                    if modal.IsModal():
                                        modal.EndModal(wx.ID_CANCEL)
                        mode_timer = wx.CallLater(50, choose_mode)
                        try:
                            button(dialog, 'Task network mode')
                        finally:
                            mode_timer.Stop()
                        assert native_remote_mode_reviewed[0] and not mode_errors, mode_errors
                        assert 'APPROVED_REMOTE' in child(
                            dialog, 'Preview, language inventory and charge status').GetValue()
                        assert not requests and not approvals, 'Mode selection must not authorize dispatch.'
                    button(dialog, 'Fetch languages')
                    phase[0] = 1
                elif phase[0] == 1 and not frame.working:
                    assert [row[0] for row in requests] == ['languages'], (
                        'Expected one approved discovery; got routes: ' + repr([row[0] for row in requests]))
                    source = child(dialog, 'Source language')
                    source.SetSelection(next(i for i, label in enumerate(source.GetItems()) if label.startswith('en —')))
                    target = child(dialog, 'Target language')
                    target.SetSelection(next(i for i, label in enumerate(target.GetItems()) if label.startswith('uk —')))
                    child(dialog, 'Maximum approved reservation in USD; no default price').ChangeValue('0' if args.local else '1')
                    button(dialog, 'Preview')
                    assert [row[0] for row in requests] == ['languages']
                    phase[0] = 2
                elif phase[0] == 2:
                    button(dialog, 'Translate / resume')
                    phase[0] = 3
                elif phase[0] == 3 and not frame.working:
                    rows = service.list()
                    assert len(rows) == 1 and rows[0]['status'] == 'complete'
                    assert child(dialog, 'Accepted translation derivative; not a source quotation').GetValue().startswith('Синтетичний')
                    assert not child(dialog, 'Selected text; originals remain unchanged').IsEnabled()
                    button(dialog, 'Export derivative')
                    phase[0] = 4
                elif phase[0] == 4 and not frame.working:
                    outputs = list(exports.glob('Translation-*'))
                    assert len(outputs) == 1
                    output = outputs[0]
                    report = json.loads((output / 'translation-provenance.json').read_text(encoding='utf-8'))
                    assert report['quotation_authority'] is False
                    assert report['schema'] == ('carr-translation-export/4' if args.local else 'carr-translation-export/3')
                    if args.local:
                        assert report['local_runtime_identity'] == 'not attested by the local API'
                        assert not vault.values
                    assert (output / 'structured-bilingual.html').is_file()
                    assert (output / 'structured-translation.json').is_file()
                    assert sha256(source_file.read_bytes()).hexdigest() == source_digest
                    assert (output / 'original.txt').read_bytes() == original.encode()
                    draft = NarrationDraft.from_dict(json.loads(
                        (output / 'translation.narration.json').read_text(encoding='utf-8')), source_text=original)
                    assert draft.source_range(0, len(draft.text))[2] is False
                    for name, digest in report['files'].items():
                        assert sha256((output / name).read_bytes()).hexdigest() == digest
                    assert len(approvals) == 2
                    assert [row[0] for row in requests] == ['languages', 'text']
                    final.update(schema='carr-native-translation-smoke/1', status='PASS',
                        installed_module=str(Path(providers.__file__).resolve()), native_controls=True,
                        native_retained_document_selection=True, structured_export=True,
                        synthetic_provider_requests=2, exact_reviewed_pair='en->uk', source_immutable=True,
                        quotation_authority=False, derivative_hashes=report['files'],
                        approval_and_folder_picker='injected explicit synthetic decisions',
                        actual_google_api='NOT_RUN', actual_credential_vault='NOT_RUN', nvda='NOT_RUN')
                    phase[0] = 5
                    active[0] = False
                    timer.Stop()
                    button(dialog, 'Close')
            except BaseException as exc:
                failures.append(type(exc).__name__ + ': ' + str(exc))
                import traceback
                traceback.print_exc()
                print('FAIL: native translation phase ' + str(phase[0]) + ': ' + failures[-1], flush=True)
                active[0] = False
                timer.Stop()
                frame.cancel_event.set()
                if dialog is not None:
                    close = wx.CloseEvent(wx.EVT_CLOSE.typeId, dialog.GetId())
                    dialog.GetEventHandler().ProcessEvent(close)
                else:
                    wx.CallAfter(app.ExitMainLoop)

            finally:
                if active[0]:
                    timer = wx.CallLater(50, drive)

        # A modal disables its parent frame. Use a parent-independent timer
        # so the driver and its deadline continue inside the modal loop.
        timer = wx.CallLater(50, drive)
        def open_workspace():
            try:
                show_translation(frame, initial_text=original, title='Synthetic public source', service=service)
            except BaseException as exc:
                failures.append(type(exc).__name__ + ': ' + str(exc))
            finally:
                # Exit the outer loop only after the modal has fully unwound.
                print('Native translation modal returned; phase:', phase[0], flush=True)
                wx.CallAfter(app.ExitMainLoop)
        wx.CallAfter(open_workspace)
        import faulthandler
        faulthandler.dump_traceback_later(100)
        try:
            app.MainLoop()
        finally:
            faulthandler.cancel_dump_traceback_later()
            active[0] = False
            timer.Stop()
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            wx.MessageBox, wx.DirDialog = native_message_box, native_dir_dialog
            translation_sources.choose_translation_sources = native_source_selector
            for source_timer in source_timers:
                source_timer.Stop()
            frame.Destroy()
        if failures or phase[0] != 5:
            raise RuntimeError('Native translation probe failed: ' + '; '.join(failures or ['incomplete flow']))
    final.update(native_remote_task_mode=('PASS' if native_remote_mode_reviewed[0] else 'NOT_APPLICABLE'),
                 native_connection_profiles=native_profile_ui,
                 adapter='libretranslate-local' if args.local else 'google-translation-v2',
                 local_runtime_inference='NOT_RUN', local_model_identity='NOT_ATTESTED',
                 transport='Injected synthetic responses; actual loopback transport has a separate strict suite')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(final, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(final, ensure_ascii=True))


if __name__ == '__main__':
    main()
