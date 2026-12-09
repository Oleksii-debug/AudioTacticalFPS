"""Ordinary native review of inert provider choices in the existing NVDA host.

Fixture preparation uses real complete backup/restore APIs and is disclosed.
Only foreground keyboard input opens libraries, creates the current account,
declines/cancels review and explicitly applies the two restored scopes. The
owning host retains its original deadlines, audio capture and normal shutdown.
"""
from hashlib import sha256
import importlib
import importlib.util
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4


CURRENT_ACCOUNT = 'Reconnected preference account'
SOURCE_TEXT = 'Exact retained preference recovery source. Незмінний оригінал.'
INITIAL_TITLE = 'Review restored connection choices'
FINAL_TITLE = 'Apply reviewed connection choices'
UNCHANGED = 'Restored connection choices were left unchanged.'
SAVED = 'Reviewed connection choices saved. Every task still needs separate approval.'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def tree_identity(root):
    paths = sorted(path for path in root.rglob('*') if path.is_file())
    require(len(paths) <= 100 and sum(path.stat().st_size for path in paths) <= 16 * 1024 * 1024,
            'The authored preference fixture exceeds its retained-file bound.')
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in paths}


def fixture(root):
    """Produce actual portable settings; never fake a restored-root envelope."""
    from carr_library.application import LibraryApp
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    from carr_library.provider_preferences import ProfileChoice, ProviderPreferences, ProviderPreferenceStore
    from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderProfile, ProviderRequest
    root.mkdir(exist_ok=False)
    app = LibraryApp(root / 'source')
    project = app.create_workspace('Retained preference project')
    source = app.add_text(project, 'Preference recovery original', SOURCE_TEXT)
    original_hit, = app.search(project, 'retained')
    profiles = ProfileStore(app.root / 'api-connections.json')
    old = profiles.save(ProviderProfile('old-reviewed-account', 'Previous synthetic account',
        'openai-compatible', 'https://restored.invalid/v1', 'retained-model', ('llm',)))
    preferences = ProviderPreferenceStore(app.root, profiles)
    default = (('llm', ProfileChoice.of(old)),)
    saved = preferences.save(ProviderPreferences('LOCAL_ONLY', (ProfileChoice.of(old),), default))
    preferences.save(ProviderPreferences('HYBRID', (ProfileChoice.of(old),), default),
                     project=project, expected_token=saved.token)
    request = ProviderRequest('llm', 'Unsent synthetic previous request.')
    approval = JobApproval('old-recovery-job', old.fingerprint, (request.fingerprint(old),),
                           budget_micros=1, mode='HYBRID')
    BudgetLedger(app.root / 'api-operations.sqlite').reserve(
        'old-recovery-operation', approval, request.fingerprint(old), 1)
    archive = root / 'backup'
    manifest = create_backup(app, archive)
    verify_backup(archive, manifest)
    restored = restore_backup(archive, root / 'restored', manifest)
    raw = (app.root / 'api-preferences.json').read_bytes()
    data = dict(root=root, source=app.root, archive=archive, restored=restored,
                manifest=manifest, project=project, old_profile=old,
                source_asset=source['asset'], raw=raw, raw_sha256=sha256(raw).hexdigest(),
                original_quote=original_hit.quote, original_edition=original_hit.edition_id,
                original_page=original_hit.page,
                original_revision=original_hit.revision, original_citation=original_hit.citation,
                source_identity=tree_identity(app.root), archive_identity=tree_identity(archive))
    verify_inert(data)
    return data


def verify_inputs(data):
    require(tree_identity(data['source']) == data['source_identity'],
            'The original preference library changed.')
    require(tree_identity(data['archive']) == data['archive_identity'],
            'The verified preference backup changed.')


def verify_no_authority(data):
    from carr_library.providers import ProfileStore
    root = data['restored']
    require(not (root / 'api-operations.sqlite').exists()
            and not (root / 'api-task-reviews').exists(),
            'Preference recovery created request or budget authority.')
    require(all(row.credential_ref is None for row in ProfileStore(root / 'api-connections.json').profiles()),
            'Preference recovery retained a usable credential.')


def verify_inert(data):
    from carr_library.provider_preferences import (
        SCOPE_FILENAME, ProviderPreferences, ProviderPreferenceStore)
    from carr_library.providers import ProviderError
    require((data['restored'] / 'api-preferences.json').read_bytes() == data['raw'],
            'Declining or cancelling changed retained preference bytes.')
    store = ProviderPreferenceStore(data['restored'])
    for project in ('library', data['project']):
        snapshot = store.load(project)
        require(snapshot.restored_inactive and snapshot.preferences == ProviderPreferences()
                and snapshot.library_scope is None,
                'A restored scope became active before its explicit all-scope review.')
        try:
            store.task('llm', project=project)
        except ProviderError as error:
            require('No default account is saved' in str(error),
                    'The retained default failed for a different reason.')
        else:
            raise AssertionError('An old restored default admitted a task before explicit review.')
    require(not (data['restored'] / SCOPE_FILENAME).exists(),
            'Passive restored choices created or retained a live continuity marker.')
    require(store.path.read_bytes() == data['raw'],
            'Inspecting inert scopes or refusing their defaults changed retained preference bytes.')
    verify_no_authority(data)
    verify_inputs(data)


def verify_result(data, current):
    from carr_library.application import LibraryApp
    from carr_library.provider_preferences import ProfileChoice, ProviderPreferences, ProviderPreferenceStore
    from carr_library.providers import ProfileStore
    root = data['restored']
    profiles = ProfileStore(root / 'api-connections.json').profiles()
    require(len(profiles) == 1 and profiles[0] == current and current.id != data['old_profile'].id
            and current.name == CURRENT_ACCOUNT and current.local and current.credential_ref is None,
            'The restored choices did not bind the exact current account.')
    store = ProviderPreferenceStore(root)
    choice = ProfileChoice.of(current)
    modes = {'library': 'LOCAL_ONLY', data['project']: 'HYBRID'}
    for project, mode in modes.items():
        expected = ProviderPreferences(mode, (choice,), (('llm', choice),))
        snapshot = store.load(project)
        require(not snapshot.restored_inactive and snapshot.library_scope
                and snapshot.preferences == expected,
                'The restored scope, mode, allowed account or default differs from the native choices.')
        selected, policy = store.task('llm', project=project)
        require(selected == current and policy.mode == mode and policy.project == project
                and policy.library_scope == snapshot.library_scope
                and policy.explicit_override is False,
                'Reopened defaults do not select the exact reviewed scope and account.')
    raw = store.path.read_bytes()
    value = json.loads(raw)
    require(value['library_root'] == str(root) and set(value['projects']) == set(modes)
            and data['old_profile'].id not in raw.decode('utf-8'),
            'A foreign scope or old account binding remains active.')
    app = LibraryApp(root)
    require(app.assets.resolve(data['source_asset']).read_bytes() == SOURCE_TEXT.encode(),
            'Preference recovery changed the retained original bytes.')
    hit, = app.search(data['project'], 'retained')
    # A search ref is an ephemeral read capability. Portable identity is the
    # retained workspace/edition/revision/page/citation plus exact original bytes.
    require(hit.quote == data['original_quote'] and hit.workspace == data['project']
            and hit.edition_id == data['original_edition'] and hit.page == data['original_page']
            and hit.revision == data['original_revision'] and hit.citation == data['original_citation'],
            'Reopened local source text or citation differs after preference recovery.')
    verify_no_authority(data)
    verify_inputs(data)
    return dict(preferences_sha256=sha256(raw).hexdigest(), retained_sha256=data['raw_sha256'],
                current_profile_id=current.id, current_profile_fingerprint=current.fingerprint,
                scopes=modes, source_and_backup_unchanged=True, original_text_exact=True,
                request_authority_created=False, credentials_restored=False)


def load_sibling(name):
    path = Path(__file__).with_name(name)
    require(path.is_file(), 'The current owned native support file is absent: ' + name)
    spec = importlib.util.spec_from_file_location('preference_recovery_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_restored_preferences_journey(context):
    """One added stage in native_res14_connections_smoke, with the same context."""
    from carr_library.provider_preference_transfer import review_restored_preferences
    from carr_library.providers import ProfileStore
    from carr_library.ui.library_lifecycle_labels import library_text
    wx, o, frame, state = context.wx, context.o, context.frame, context.state
    old_root, old_hwnd = Path(frame.library.root), int(frame.GetHandle())
    old_requests = len(context.peer.requests)
    old_receipt = json.dumps(context.report['provider_receipt'], sort_keys=True)
    report = dict(status='FAIL', fixture_initiation='production complete backup and restore APIs',
                  acceptance_initiation='native emulated foreground keyboard',
                  physical_keyboard='NOT_RUN', manual_listening='NOT_RUN', checks=[],
                  menus=[], directories=[], confirmations=[], speech_assertions=[],
                  old_root=str(old_root), frame_hwnd=old_hwnd,
                  helper_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    context.report['provider_preference_recovery_journey'] = report
    modules = ('carr_library.provider_preferences', 'carr_library.provider_preference_transfer',
               'carr_library.library_backup', 'carr_library.ui.provider_preference_recovery',
               'carr_library.ui.api_connections', 'carr_library.ui.api_connection_labels')
    report['product_sha256'] = {name: sha256(Path(importlib.import_module(name).__file__).read_bytes()).hexdigest()
                                for name in modules}
    recovery = load_sibling('native_application_recovery_smoke.py')
    verify_live_allowed_accounts = load_sibling('native_provider_preferences_journey.py').verify_live_allowed_accounts
    observer = load_sibling('probe_literature_matrix_providers.py')
    native = recovery.Foreground()

    def check(name, condition):
        o.check('restored preferences: ' + name, condition)
        report['checks'].append(name)

    def speech(name, disclosure, required):
        row = dict(name=name, required_parts=required, events=disclosure['events'],
                   owned_hwnd=disclosure['owned_hwnd'])
        report['speech_assertions'].append(row)
        context.report.setdefault('speech_assertions', []).append(row)

    def menu():
        binding = frame.keyboard_commands.bindings.get('library.open')
        require(binding is not None, 'The ordinary library-open command is absent.')
        selected = frame.GetMenuBar().GetMenu(binding.top_index)
        ids = tuple(item.GetId() for item in selected.GetMenuItems() if not item.IsSeparator())
        wanted = binding.item.GetId()
        require(len(ids) == len(set(ids)) and wanted in ids and binding.item.IsEnabled(),
                'The ordinary library-open menu identity is ambiguous or disabled.')
        observed = []
        def highlighted(event):
            observed.append(event.GetId())
            event.Skip()
        frame.Bind(wx.EVT_MENU_HIGHLIGHT_ALL, highlighted)
        try:
            o.press(wx.WXK_F10)
            yield from o.tick('activate actual library menu')
            o.press(wx.WXK_HOME)
            for _ in range(binding.top_index):
                o.press(wx.WXK_RIGHT)
                yield from o.tick('select actual library menu')
            o.press(wx.WXK_DOWN)
            yield from o.tick('open actual library menu')
            o.press(wx.WXK_HOME)
            for _ in range(ids.index(wanted)):
                o.press(wx.WXK_DOWN)
                yield from o.tick('navigate actual library-open item')
            yield from o.wait(lambda: bool(observed) and observed[-1] == wanted,
                              'exact library-open command is highlighted')
            report['menus'].append(dict(command_id='library.open', selected_id=wanted,
                                         complete_menu_ids=ids, observed_highlights=observed))
            o.press(wx.WXK_RETURN)
            yield from o.tick('activate actual library-open command')
        finally:
            frame.Unbind(wx.EVT_MENU_HIGHLIGHT_ALL, handler=highlighted)

    def open_library(path):
        yield from menu()
        title = library_text(frame, 'Choose an existing research-library data folder')
        yield from o.wait(lambda: native.title(title), 'actual library-folder picker')
        hwnd = native.title(title)
        deadline = monotonic() + 15
        observed = yield from recovery.native_folder_address(o.simulator, native,
            hwnd=hwnd, title=title, destination=path, alt_key=wx.WXK_ALT,
            control_key=wx.WXK_CONTROL, enter_key=wx.WXK_RETURN,
            type_text=o.type_ascii, actions=o.actions, wait=o.wait)
        targets = [dict(hwnd=row['hwnd']) for row in native.children(hwnd)
                   if row['class_name'] == 'ToolbarWindow32' and row['visible']]
        require(targets and len(targets) <= 16 and deadline > monotonic(),
                'The native restored-folder address is absent or unbounded.')
        rows = observer.observe(wx.GetApp(), targets, min(10.0, deadline - monotonic()))
        require(native.title(title) == hwnd, 'The observed library-folder picker changed.')
        observed['shell_address'] = recovery.selected_folder_address(rows, str(path))
        observed['provider_observations'] = rows
        report['directories'].append(observed)
        for _ in range(60):
            buttons = [row for row in native.children(hwnd) if row['class_name'] == 'Button'
                       and row['visible'] and row['enabled']
                       and row['text'].replace('&', '') in ('Select Folder', 'OK', 'Open')]
            require(len(buttons) == 1, 'The owned library-folder confirmation is ambiguous.')
            if native.focus() == buttons[0]['hwnd']:
                break
            o.press(wx.WXK_TAB)
            yield from o.tick('Tab to actual folder confirmation')
        else:
            raise AssertionError('Native keyboard could not reach library-folder confirmation.')
        o.press(wx.WXK_RETURN)
        yield from o.wait(lambda: not native.title(title) and not frame.working
                          and Path(frame.library.root) == path,
                          'ordinary keyboard opens exact library folder', 30)
        check('same actual frame after folder open', int(frame.GetHandle()) == old_hwnd
              and bool(o.native.IsWindow(old_hwnd)))

    def question(title, label, *, accept, parts):
        translated = o.tr(title)
        yield from o.wait(lambda: o.window_text(o.native.GetForegroundWindow()) == translated,
                          'actual restored-choice confirmation')
        no = o.consent_button(o.consent_controls(title), affirmative=False)
        yield from o.wait(lambda: int(o.native.GetFocus() or 0) == no,
                          'actual restored-choice confirmation defaults to No')
        record = dict(label=label, title=translated, dialog_hwnd=int(o.native.GetForegroundWindow()),
                      default_focus_hwnd=no, default_no=True, accepted=accept)
        disclosure = {}
        yield from o.wait(lambda: o.review_disclosure(label, translated, parts, disclosure),
                          'NVDA reads restored-choice review', 20)
        speech(label, disclosure, [translated, *parts])
        record['disclosure'] = disclosure['observation']
        if accept:
            yes = o.consent_button(o.consent_controls(title), affirmative=True)
            for _ in range(4):
                if int(o.native.GetFocus() or 0) == yes:
                    break
                o.press(wx.WXK_TAB)
                yield from o.tick('explicitly select restored-choice Yes')
            require(int(o.native.GetFocus() or 0) == yes, 'Actual restored-choice Yes did not receive focus.')
            record['accepted_focus_hwnd'] = yes
        report['confirmations'].append(record)
        o.press(wx.WXK_RETURN)
        yield from o.tick('activate actual restored-choice confirmation')

    def choose(title, position, *, cancel=False):
        yield from o.wait(lambda: o.modal(title), 'actual restored scope choice')
        dialog = o.modal(title)
        lists = [control for control in o.children(dialog) if isinstance(control, wx.ListBox)]
        require(len(lists) == 1 and 0 <= position < lists[0].GetCount(),
                'The restored scope choice has no unique requested native row.')
        check('restored mode/default requires explicit selection', lists[0].GetSelection() == 0)
        yield from o.tab_to(lists[0])
        if cancel:
            o.press(wx.WXK_ESCAPE)
        else:
            o.press(wx.WXK_HOME)
            for _ in range(position):
                o.press(wx.WXK_DOWN)
                yield from o.tick('select current restored scope choice')
            yield from o.wait(lambda: lists[0].GetSelection() == position,
                              'native restored scope choice equals the requested row')
            o.press(wx.WXK_RETURN)
        yield from o.wait(lambda: not o.shown(dialog), 'restored scope picker retires')

    future = frame.executor.submit(fixture, Path(context.destination) / ('preference-recovery-' + uuid4().hex))
    yield from o.wait(future.done, 'prepare actual inert preference backup and restore', 30)
    data = future.result()
    report['fixture'] = dict(source=str(data['source']), archive=str(data['archive']),
        restored=str(data['restored']), manifest_sha256=data['manifest'],
        retained_preferences_sha256=data['raw_sha256'], project=data['project'])
    yield from open_library(data['restored'])
    yield from o.open_connections()
    check('ordinary restored account list starts empty', not state['dialog'].rows)
    yield from o.button(state['dialog'], '&Add profile')
    yield from o.configure(CURRENT_ACCOUNT)
    yield from o.read_status(state['dialog'],
        'Profile saved. No credential test or generation request was sent.', 'reconnected current fixture account')
    current, = ProfileStore(data['restored'] / 'api-connections.json').profiles()
    require(current.name == CURRENT_ACCOUNT and current.local and current.credential_ref is None,
            'The actual current local profile was not saved without credentials.')
    before_profiles = (data['restored'] / 'api-connections.json').read_bytes()
    review = review_restored_preferences(data['restored'])
    require(len(review.projects) == 2, 'The authored recovery fixture must retain two scopes.')
    no_authority_text = ('Previous request permissions, credentials and budgets are not restored.'
        if context.report['language'] == 'en' else
        'Попередні дозволи на запити, облікові дані та бюджети не відновлюються.')

    for outcome in ('initial-no', 'scope-cancel', 'final-no', 'apply'):
        label = 'restored preferences ' + outcome
        o.mark(label)
        o.review_mark(label)
        yield from o.button(state['dialog'], 'Review restored choices (&W)')
        yield from question(INITIAL_TITLE, label, accept=outcome != 'initial-no', parts=[no_authority_text])
        if outcome != 'initial-no':
            final_label = label + ' final review'
            o.mark(final_label)
            o.review_mark(final_label)
            for project, saved in review.projects:
                title = o.tr('Review mode for {scope}; saved mode: {mode}').format(scope=project, mode=saved.mode)
                yield from choose(title, 0 if project == 'library' else 2, cancel=outcome == 'scope-cancel')
                if outcome == 'scope-cancel':
                    break
                yield from o.wait(lambda: o.modal('Allowed accounts'), 'actual current-account picker')
                dialog = o.modal('Allowed accounts')
                lists = [control for control in o.children(dialog) if isinstance(control, wx.ListBox)]
                require(len(lists) == 1 and lists[0].GetCount() == 1,
                        'Restored accounts were preselected or the current account list differs.')
                check('current account starts unselected',
                      verify_live_allowed_accounts(wx, lists[0], ()) == ())
                yield from o.tab_to(lists[0])
                o.press(wx.WXK_HOME)
                o.press(wx.WXK_SPACE)
                yield from o.tick('native restored account check')
                verify_live_allowed_accounts(wx, lists[0], (0,))
                o.press(wx.WXK_RETURN)
                yield from o.wait(lambda: not o.shown(dialog), 'allowed-account picker retires')
                capability, old_choice = saved.defaults[0]
                require(len(saved.defaults) == 1 and capability == 'llm', 'Unexpected retained default fixture.')
                title = o.tr('Review {task} default for {scope}; saved account: {account}').format(
                    task=o.tr(capability), scope=project, account=old_choice.id)
                yield from choose(title, 2)
            if outcome != 'scope-cancel':
                yield from question(FINAL_TITLE, final_label, accept=outcome == 'apply',
                                    parts=[CURRENT_ACCOUNT, 'HYBRID', 'LOCAL'])
        yield from o.wait(lambda: o.modal('AI and API connections'), 'review returns to ordinary Settings')
        yield from o.read_status(state['dialog'], SAVED if outcome == 'apply' else UNCHANGED,
                                 label + ' status')
        check('review sends no request or profile mutation', len(context.peer.requests) == old_requests
              and (data['restored'] / 'api-connections.json').read_bytes() == before_profiles)
        if outcome != 'apply':
            verify_inert(data)
            check(outcome + ' preserves all inert settings and original data', True)
        else:
            report['result'] = verify_result(data, current)
            check('both scopes bind exact current choices without approval', True)

    yield from o.button(state['dialog'], 'Cl&ose')
    yield from o.wait(lambda: o.modal('AI and API connections') is None, 'restored Settings closes')
    yield from o.open_connections()
    check('ordinary reopened Settings retains the one current account',
          len(state['dialog'].rows) == 1 and state['dialog'].rows[0] == current)
    verify_result(data, current)
    yield from o.button(state['dialog'], 'Cl&ose')
    yield from o.wait(lambda: o.modal('AI and API connections') is None, 'reopened Settings closes')
    yield from open_library(old_root)
    check('original provider receipt remains exact',
          json.dumps(context.report['provider_receipt'], sort_keys=True) == old_receipt)
    check('no request or provider error during recovery',
          len(context.peer.requests) == old_requests and not context.peer.errors)
    check('same live desktop and original library returned', Path(frame.library.root) == old_root
          and int(frame.GetHandle()) == old_hwnd and not frame._closing and not frame.working
          and not frame.operation_progress.closed and wx.GetApp().IsMainLoopRunning())
    report.update(status='PASS', actual_native_keys=True, owned_nvda=True, default_no=True,
        cancelled_unchanged=True, final_no_unchanged=True, explicit_two_scope_rebind=True,
        additional_requests=0, same_frame=True, final_root=str(frame.library.root),
        host_shutdown='deferred to unchanged owning probe')
    return report
