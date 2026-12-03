"""Native DOI/ISBN acquisition with exact source and independent accessibility APIs.

The real application, SQLite, dialog and worker run against one controlled
Crossref response and one explicitly selected OpenAlex singleton. Only the HTTP
boundary is replaced; no public API is called.
This gate records real UIA/MSAA and native keys, not speech or manual acceptance.
"""
import argparse
import ctypes
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback


CHECKOUT = Path(__file__).resolve().parents[2]
ISBN_INPUT = '0-306-40615-2'
ISBN = '9780306406157'
SELECTED_DOI = '10.1234/isbn-native-chapter'
SELECTED_TITLE = 'Розділ & AT&T — Prameň {literal}'
OPENALEX_DOI = '10.1234/openalex-native'
OPENALEX_TITLE = 'OpenAlex — джерело & {literal}'
EXPECTED = {
    'en': {
        'isbn': 'ISBN-10 or ISBN-13 for exact Crossref lookup',
        'matches': 'Crossref ISBN matches; choose a deposited DOI to review',
        'lookup': 'Search ISBN in Crossref',
        'offline_error': 'Enable online access explicitly before looking up an ISBN.',
        'count': 'Returned 2 of 2 reported matches.',
    },
    'uk': {
        'isbn': 'ISBN-10 або ISBN-13 для точного пошуку в Crossref',
        'matches': 'Збіги ISBN у Crossref; виберіть зареєстрований DOI для перегляду',
        'lookup': 'Знайти ISBN у Crossref (I)',
        'offline_error': 'Явно дозвольте доступ до інтернету перед пошуком ISBN.',
        'count': 'Повернуто 2 із 2 заявлених збігів.',
    },
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run(args, report):
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted',
            'Use a disposable GitHub-hosted Windows acceptance runner.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Use Python -I -B.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'This gate qualifies uninstalled source only.')
    head = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                   cwd=CHECKOUT, text=True, timeout=10).strip()
    require(head == args.source_commit, 'The checkout must match the requested source.')
    sys.path[:0] = [str(CHECKOUT / 'src'), str(CHECKOUT), str(Path(__file__).resolve().parent)]
    import wx
    import bootstrap
    from carr_library import application
    from carr_library.acquisition import models, providers, service
    from carr_library.research.academic_library import AcademicLibrary
    from carr_library.ui import acquisition_dialog, desktop_app
    from probe_literature_matrix_providers import observe, ROLES
    from native_federated_provider_smoke import validate_rows
    origin_path = CHECKOUT / 'scripts/windows_nvda_reader_smoke.py'
    spec = importlib.util.spec_from_file_location('isbn_probe_source_origins', origin_path)
    source_origins = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source_origins)

    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p
    window_pid = ctypes.windll.user32.GetWindowThreadProcessId
    window_pid.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    window_pid.restype = ctypes.c_ulong
    deadline = monotonic() + args.timeout
    names = EXPECTED[args.language]
    failures, timers, requests = [], [], []
    frame = form = temporary = None

    def checked(message, condition):
        require(condition, message)
        report['checks'].append(message)

    def pump(predicate):
        while monotonic() < deadline:
            gui.Yield()
            require(not failures, '\n'.join(failures))
            if predicate():
                return
            wx.MilliSleep(20)
        raise TimeoutError('The native ISBN acquisition workflow exceeded its deadline.')

    def owned_foreground():
        handle = int(foreground() or 0)
        owner = ctypes.c_ulong()
        require(handle == int(form.GetHandle()) and window_pid(handle, ctypes.byref(owner))
                and owner.value == os.getpid(),
                'Only the exact owned acquisition dialog may receive a native key.')

    def press(key, modifiers=wx.MOD_NONE):
        owned_foreground()
        require(simulator.Char(key, modifiers), 'Windows refused the native keyboard event.')
        report['keyboard_events'].append(dict(key=key, modifiers=modifiers))

    def tab_to(target):
        for _ in range(24):
            if wx.Window.FindFocus() is target:
                return
            press(wx.WXK_TAB)
            gui.Yield()
            require(not failures, '\n'.join(failures))
        raise AssertionError('Native Tab did not reach the requested enabled control.')

    def observe_state(label, matches=False):
        controls = [('isbn', form.isbn, 'text', names['isbn']),
                    ('lookup', form.isbn_lookup_button, 'button', names['lookup'])]
        if matches:
            controls.append(('matches', form.isbn_matches, 'choice', names['matches']))
        wanted = []
        for key, control, role, name in controls:
            target = dict(control=key, hwnd=int(control.GetHandle()),
                          expected_name=name, expected_uia_role=ROLES[role][0],
                          expected_msaa_role=ROLES[role][1],
                          expected_focus=key == ('matches' if matches else 'isbn'))
            if key == 'isbn':
                target.update(value_pattern='value', expected_value=ISBN_INPUT, expected_readonly=False)
            wanted.append(target)
        observation = dict(state=label, targets=wanted, rows=[], status='FAIL')
        report['native_providers'].append(observation)
        remaining = min(15.0, deadline - monotonic())
        require(remaining > 0, 'No time remains for actual provider observation.')
        observation['rows'] = observe(gui, wanted, remaining)
        require(not failures, '\n'.join(failures))
        validate_rows(wanted, observation['rows'])
        checked(label + ': provider observation preserves focus',
                wx.Window.FindFocus() is (form.isbn_matches if matches else form.isbn))
        observation['status'] = 'PASS'

    def response(consent):
        require(consent.allowed is True and consent.purpose == 'metadata', 'Explicit metadata consent required.')
        def request(value, *, cancelled):
            require(not cancelled(), 'A revoked request cannot contact the controlled provider.')
            if value.provider == 'openalex':
                require(value.endpoint ==
                        'https://api.openalex.org/works/https://doi.org/10.1234%2Fopenalex-native'
                        and value.query == (), 'OpenAlex must receive only one exact keyless DOI singleton.')
                requests.append(dict(provider=value.provider, endpoint=value.endpoint, query=value.query))
                return json.dumps(dict(id='https://openalex.org/W123456789',
                    doi='https://doi.org/' + OPENALEX_DOI, title=OPENALEX_TITLE,
                    display_name=OPENALEX_TITLE, type='article', publication_year=2024,
                    language='uk', authorships=[], locations=[], locations_count=0),
                    ensure_ascii=False).encode('utf-8')
            require(value.provider == 'crossref' and value.endpoint == 'https://api.crossref.org/works'
                    and value.query == (('filter', 'isbn:' + ISBN), ('rows', '10')),
                    'The only request must be exact, bounded Crossref ISBN lookup.')
            requests.append(dict(provider=value.provider, endpoint=value.endpoint, query=value.query))
            return json.dumps({'status': 'ok', 'message-type': 'work-list', 'message': {
                'total-results': 2, 'items-per-page': 10, 'items': [
                    {'DOI': '10.1234/isbn-native-book', 'ISBN': [ISBN], 'type': 'book',
                     'title': ['Synthetic deposited book']},
                    {'DOI': SELECTED_DOI, 'ISBN': ['0306406152'], 'type': 'book-chapter',
                     'title': [SELECTED_TITLE], 'author': [{'given': 'Олена', 'family': 'Коваль'}]},
                ]}}, ensure_ascii=False).encode('utf-8')
        return request

    try:
        temporary = TemporaryDirectory(prefix='resonance-isbn-native-', dir=os.environ['RUNNER_TEMP'])
        library = application.LibraryApp(Path(temporary.name) / 'library')
        workspace = library.create_workspace('Synthetic ISBN acceptance — Україна')
        source = library.add_text(workspace, 'Original source & exact edition',
                                  'Unchanged original text. Незмінне джерело — citácia.')
        original = library.assets.resolve(source['asset'])
        original_bytes = original.read_bytes()
        library._acquisition_service = service.AcquisitionService(library, transport_factory=response)
        frame = desktop_app.DesktopFrame(library, ui_language=args.language)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        pump(lambda: frame.active is not None and frame.active[0] == workspace and not frame.working)
        host_scope = frame.active
        form = acquisition_dialog.AcquisitionDialog(frame, workspace)

        def scenario():
            try:
                pump(lambda: wx.Window.FindFocus() is form.doi
                     and int(foreground() or 0) == int(form.GetHandle()))
                checked('opening the actual dialog performs no network request', not requests)
                checked('existing Crossref-only DOI defaults and offline consent remain exact',
                        form.providers['crossref'].GetValue()
                        and not any(control.GetValue() for key, control in form.providers.items() if key != 'crossref')
                        and not form.online.GetValue())
                tab_to(form.isbn)
                owned_foreground()
                require(simulator.Text(ISBN_INPUT.encode('ascii')), 'Windows refused native ISBN text input.')
                report['keyboard_events'].append(dict(text=ISBN_INPUT))
                pump(lambda: form.isbn.GetValue() == ISBN_INPUT)
                observe_state('native ISBN entry before consent')
                tab_to(form.isbn_lookup_button)
                press(wx.WXK_RETURN)
                pump(lambda: wx.Window.FindFocus() is form.status)
                checked('native ISBN lookup without consent fails before HTTP',
                        form.status.GetValue() == names['offline_error'] and not requests and not form.pending)
                tab_to(form.online)
                press(wx.WXK_SPACE)
                pump(lambda: form.online.GetValue())
                checked('checking online consent alone performs no request', not requests)
                tab_to(form.isbn_lookup_button)
                press(wx.WXK_RETURN)
                pump(lambda: not form.pending and len(form.isbn_previews) == 2)
                checked('one exact ISBN request returns an explicitly unselected native choice',
                        len(requests) == 1 and form.isbn_matches.GetCount() == 2
                        and form.isbn_matches.GetSelection() == -1 and form.preview is None
                        and not form.save_button.IsEnabled() and not form.download_button.IsEnabled())
                checked('the native status exposes bounded Crossref coverage',
                        names['count'] in form.status.GetValue())
                observe_state('unselected Crossref results after explicit lookup', matches=True)
                press(wx.WXK_DOWN, wx.MOD_ALT)
                press(wx.WXK_END)
                press(wx.WXK_RETURN)
                pump(lambda: form.preview is not None and form.preview.doi == SELECTED_DOI
                     and wx.Window.FindFocus() is form.metadata_preview)
                checked('native choice explicitly selects the second deposited chapter without DOI follow-up',
                        form.isbn_matches.GetSelection() == 1 and len(requests) == 1
                        and SELECTED_TITLE in form.metadata_preview.GetValue()
                        and form.preview.metadata.raw_sha256 in form.metadata_preview.GetValue()
                        and form.save_button.IsEnabled() and not form.download_button.IsEnabled())
                tab_to(form.online)
                press(wx.WXK_SPACE)
                pump(lambda: not form.online.GetValue())
                checked('consent revocation discards the candidate list but preserves the reviewed local proposal',
                        form.isbn_previews == () and form.preview is not None
                        and form.preview.doi == SELECTED_DOI and not form.isbn_matches.IsEnabled())
                tab_to(form.save_button)
                press(wx.WXK_SPACE)
                pump(lambda: not form.pending and form.changed and wx.Window.FindFocus() is form.status)
                with library.read(workspace) as db:
                    references = AcademicLibrary(db, workspace).list()
                checked('native local save retains the explicitly selected DOI and literal title',
                        len(references) == 1 and references[0].doi == SELECTED_DOI
                        and references[0].title == SELECTED_TITLE and references[0].item_type == form.preview.metadata.item_type
                        and len(requests) == 1)
                report['saved_reference_id'] = references[0].id
                tab_to(form.doi)
                owned_foreground()
                require(simulator.Text(OPENALEX_DOI.encode('ascii')), 'Windows refused native DOI text input.')
                report['keyboard_events'].append(dict(text=OPENALEX_DOI))
                pump(lambda: form.doi.GetValue() == OPENALEX_DOI)
                tab_to(form.providers['crossref'])
                press(wx.WXK_SPACE)
                pump(lambda: not form.providers['crossref'].GetValue())
                tab_to(form.providers['openalex'])
                press(wx.WXK_SPACE)
                pump(lambda: form.providers['openalex'].GetValue())
                checked('explicitly selecting OpenAlex alone performs no HTTP request', len(requests) == 1)
                target = dict(control='openalex', hwnd=int(form.providers['openalex'].GetHandle()),
                              expected_name='OpenAlex', expected_uia_role=ROLES['check'][0],
                              expected_msaa_role=ROLES['check'][1], expected_focus=True)
                observation = dict(state='explicit optional OpenAlex choice', targets=[target], rows=[], status='FAIL')
                report['native_providers'].append(observation)
                remaining = min(15.0, deadline - monotonic())
                require(remaining > 0, 'No time remains for the actual OpenAlex checkbox observation.')
                observation['rows'] = observe(gui, [target], remaining)
                require(not failures, '\n'.join(failures))
                validate_rows([target], observation['rows'])
                checked('actual MSAA exposes the checked optional OpenAlex provider',
                        bool(observation['rows'][0]['msaa']['state'] & 0x10))
                checked('provider observation preserves OpenAlex keyboard focus',
                        wx.Window.FindFocus() is form.providers['openalex'])
                observation['status'] = 'PASS'
                tab_to(form.lookup_button)
                press(wx.WXK_RETURN)
                pump(lambda: wx.Window.FindFocus() is form.status)
                checked('the DOI lookup still refuses HTTP after prior consent was revoked',
                        len(requests) == 1 and not form.pending and form.preview is None)
                tab_to(form.online)
                press(wx.WXK_SPACE)
                pump(lambda: form.online.GetValue())
                checked('renewing consent does not itself query the selected DOI provider', len(requests) == 1)
                tab_to(form.lookup_button)
                press(wx.WXK_RETURN)
                pump(lambda: not form.pending and form.preview is not None
                     and form.preview.metadata.provider == 'openalex'
                     and wx.Window.FindFocus() is form.metadata_preview)
                checked('explicit DOI lookup queries only the selected keyless OpenAlex singleton',
                        len(requests) == 2 and [row['provider'] for row in requests] == ['crossref', 'openalex']
                        and form.preview.doi == OPENALEX_DOI
                        and OPENALEX_TITLE in form.metadata_preview.GetValue()
                        and not form.rights.GetValue() and not form.download_button.IsEnabled())
                with library.read(workspace) as db:
                    remaining_references = AcademicLibrary(db, workspace).list()
                checked('reviewing OpenAlex metadata does not automatically save or replace a reference',
                        len(remaining_references) == 1
                        and remaining_references[0].id == report['saved_reference_id'])
                press(wx.WXK_ESCAPE)
                # EndModal exits the outer ShowModal loop only after this
                # callback returns. The outer call and owner check below
                # verify completion; the watchdog still fails a refused close.
            except BaseException:
                failures.append(traceback.format_exc())
                frame.cancel_event.set()
                if form.IsModal():
                    form.EndModal(wx.ID_CANCEL)

        def watchdog():
            failures.append('The native ISBN modal exceeded its bounded deadline.')
            frame.cancel_event.set()
            if form.IsModal():
                form.EndModal(wx.ID_CANCEL)

        timers.append(wx.CallLater(150, scenario))
        timers.append(wx.CallLater(max(1, int(1000 * (deadline - monotonic()))), watchdog))
        form.ShowModal()
        require(not failures, '\n'.join(failures))
        checked('native Escape releases the original modal host', frame.IsEnabled())
        checked('original source bytes and host scope are unchanged',
                original.read_bytes() == original_bytes and frame.active == host_scope)
        report['original_source_sha256'] = sha256(original_bytes).hexdigest()
        report['requests'] = requests
        report['git_verified_module_sha256'] = {}
        for module in (application, models, providers, service, acquisition_dialog, desktop_app):
            path = Path(module.__file__).resolve(strict=True)
            require(path.is_relative_to(CHECKOUT / 'src/carr_library'), 'A production module came from outside source.')
            relative = 'carr-library/' + path.relative_to(CHECKOUT).as_posix()
            expected = subprocess.check_output(['git', '--no-replace-objects', 'show',
                                                args.source_commit + ':' + relative],
                                               cwd=CHECKOUT, timeout=10)
            require(path.read_bytes() == expected, 'Loaded production bytes differ from the requested Git commit.')
            report['git_verified_module_sha256'][module.__name__] = sha256(expected).hexdigest()
        report['source_module_sha256'] = source_origins.module_origins('source', required_modules=(
            'bootstrap', 'carr_library.application', 'carr_library.acquisition.models',
            'carr_library.acquisition.providers', 'carr_library.acquisition.service',
            'carr_library.ui.acquisition_dialog', 'carr_library.ui.desktop_app'))
        report['validated_namespace_origins'] = {
            name: [str(Path(path).resolve()) for path in module.__path__]
            for name, module in tuple(sys.modules.items())
            if (name in ('carr_library', 'bootstrap') or name.startswith(('carr_library.', 'bootstrap.')))
            and getattr(module, '__file__', None) is None}
        report['source_origin_helper_sha256'] = sha256(origin_path.read_bytes()).hexdigest()
        report['provider_helpers_sha256'] = {
            name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ('probe_literature_matrix_providers.py', 'probe_catalog_quality_providers.py',
                         'native_federated_provider_smoke.py')}
        require(len(report['native_providers']) == 3
                and all(row['status'] == 'PASS' for row in report['native_providers']),
                'Every actual provider observation must pass.')
        report['status'] = 'PASS'
    finally:
        try:
            for timer in timers:
                timer.Stop()
            if form is not None:
                form.dispose()
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
            if form is not None:
                form.Destroy()
            if frame is not None:
                frame.Destroy()
            gui.Yield()
        finally:
            del activation
            if temporary is not None:
                temporary.cleanup()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=90)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', source_commit=args.source_commit, language=args.language,
                  checks=[], keyboard_events=[], native_providers=[], nvda='NOT_RUN',
                  manual_keyboard='NOT_RUN', application_install='NOT_RUN',
                  provider_network='SYNTHETIC_HTTP_BOUNDARY')
    try:
        require(20 <= args.timeout <= 180, 'Use a bounded 20–180 second timeout.')
        run(args, report)
    except BaseException:
        report['status'] = 'FAIL'
        report['error'] = traceback.format_exc()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
