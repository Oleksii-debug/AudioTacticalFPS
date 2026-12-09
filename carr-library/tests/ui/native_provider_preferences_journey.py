"""Added real keyboard/NVDA provider-preference journey on owned fixtures.

The host retains its original connection, consent and lifetime observations.
This separate stage selects actual saved accounts through ordinary dialogs;
its sole approved text response comes from the host's exact synthetic peer.
"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3


FIRST = 'First preference account'
CHOSEN = 'Chosen preference account'
SAVED = 'Connection preferences saved. No task or network access was approved.'
CAPTION = 'Installed adapter capabilities; model quality and provider rights require separate review.'


def verify_live_allowed_accounts(wx, control, expected):
    """Read the actual list; the dialog caches its result only after OK."""
    if isinstance(control, wx.CheckListBox):
        selected = tuple(index for index in range(control.GetCount())
                         if control.IsChecked(index))
    else:
        selected = tuple(control.GetSelections())
    if selected != tuple(expected):
        raise AssertionError('Keyboard did not choose only the reviewed accounts.')
    return selected


def verify_review(value, profile, text, answer, operations, *, request, output):
    """Independent retained evidence must identify the exact nonfirst default."""
    expected = {'id': profile.id, 'fingerprint': profile.fingerprint}
    if not (value['schema'] == 'carr-provider-task-review/1'
            and value['mode'] == 'HYBRID' and value['project'] == 'library'
            and value['explicit_override'] is False
            and value['allowed_profiles'] == [expected]
            and value['request_hashes'] == [request.fingerprint(profile)]
            and value['max_calls'] == 1 and value['budget_micros'] == 0
            and value['capability'] == 'llm'
            and value['capability_manifest']['profile_fingerprint'] == profile.fingerprint
            and value['capability_manifest']['schema'] == 'carr-provider-capability/1'
            and operations == [(value['operation_id'], value['job_id'], 'complete')]
            and output == answer.encode()):
        raise AssertionError('The retained default task does not match the reviewed exact account.')
    encoded = json.dumps(value, ensure_ascii=False)
    if text in encoded or answer in encoded:
        raise AssertionError('A passive task policy record retained submitted content.')


def run_preferences_journey(context):
    from carr_library.provider_preferences import ProfileChoice, ProviderPreferenceStore
    from carr_library.providers import ProfileStore, ProviderRequest

    wx, o, frame, library = context.wx, context.o, context.frame, context.library
    peer, state, report = context.peer, context.state, context.report
    destination = Path(context.destination)
    initial_count = len(report['checks'])
    previous_requests = len(peer.requests)
    old_receipt = json.dumps(report['provider_receipt'], sort_keys=True)
    store = ProfileStore(library.root / 'api-connections.json')
    preferences = ProviderPreferenceStore(library.root, store)
    semantic = []

    def check(name, condition):
        o.check('provider preferences: ' + name, condition)
        semantic.append(name)

    def choose(title, index):
        yield from o.wait(lambda: o.modal(title), 'preference native choice: ' + title)
        view = o.modal(title)
        rows = [w for w in o.children(view) if isinstance(w, wx.ListBox)]
        o.require(len(rows) == 1 and 0 <= index < rows[0].GetCount(),
                  'The requested preference choice is not in the actual native list.')
        yield from o.tab_to(rows[0])
        o.press(wx.WXK_HOME)
        for _ in range(index):
            o.press(wx.WXK_DOWN)
            yield from o.tick('keyboard chooses preference row')
        yield from o.tick('native preference choice settles')
        o.require(rows[0].GetSelection() == index, 'The actual preference row differs.')
        o.press(wx.WXK_RETURN)
        yield from o.wait(lambda: not o.shown(view), 'accepted preference choice: ' + title)

    def start_preference(action):
        yield from o.button(state['dialog'], 'Connection &preferences')
        yield from choose('Preference scope', 0)
        yield from choose('Connection preferences', action)

    def read_heading(dialog):
        control = o.named(dialog, 'Connection status')
        yield from o.wait(lambda: wx.Window.FindFocus() == control,
                          'capability record receives actual focus')
        heading = o.tr(CAPTION)
        o.require(control.GetValue().startswith(heading + '\n'), 'Capability heading differs.')
        label = 'provider capability heading'
        o.mark(label)
        reader = o.research.NativeReadAll(wx, o.simulator, o.native.GetForegroundWindow,
                                         o.actions, control, heading)
        state['reader'] = reader
        try:
            yield from o.wait(lambda: reader() and o.spoken(label, [heading]),
                              'NVDA reads the passive capability heading')
            report.setdefault('speech_assertions', []).append(dict(
                name=label, required_text=heading, events=o.speech_rows(label)))
        finally:
            state.pop('reader', None)
            reader.close(suppress_errors=state.get('failed', False))

    def default_task(path, label):
        dialog = state['dialog']
        yield from o.button(dialog, 'Run a &default task')
        if dialog.workspace:
            yield from choose('Preference scope', 0)
        yield from choose('Task', 0)
        yield from o.text_dialog('Task data', context.text, multiline=True)
        yield from o.text_dialog('Approved estimated cost', '0')
        o.mark(label)
        yield from o.file_dialog('Choose a new result file', path,
                                 before_accept=lambda: o.review_mark(label))
        title = o.tr('Approve task data and estimated cost')
        yield from o.wait(lambda: o.window_text(o.native.GetForegroundWindow()) == title,
                          'actual default-task data and cost consent')
        no = o.consent_button(o.consent_controls(), affirmative=False)
        o.require(o.native.GetFocus() == no, 'The real default-task consent did not default to No.')
        # The host installs the same exact owned/fresh NVDA disclosure observer
        # used by the qualified translation and STT handoffs. Native TaskDialog
        # body text is not reliably exposed by Win32 GetWindowText.
        disclosure = {}
        yield from o.wait(lambda: o.review_disclosure(label, title,
            ['HYBRID', chosen.name, peer.endpoint], disclosure),
            'NVDA announces current exact default-task policy and account')
        report.setdefault('speech_assertions', []).append(dict(name=label,
            events=disclosure['events'], owned_hwnd=disclosure['owned_hwnd']))
        return no

    check('restored preferences start LOCAL ONLY',
          preferences.load().preferences.mode == 'LOCAL_ONLY' and not store.profiles())
    yield from o.open_connections()
    for label in (FIRST, CHOSEN):
        yield from o.button(state['dialog'], '&Add profile')
        yield from o.configure(label)
        yield from o.read_status(state['dialog'],
            'Profile saved. No credential test or generation request was sent.', label)
    rows = store.profiles()
    o.require(len(rows) == 2 and [row.name for row in rows] == [FIRST, CHOSEN],
              'The native fixture did not retain both actual accounts.')
    chosen = rows[1]

    yield from start_preference(0)
    yield from choose('Task network mode', 2)
    yield from o.read_status(state['dialog'], SAVED, 'saved HYBRID preference')
    yield from start_preference(1)
    yield from o.wait(lambda: o.modal('Allowed accounts'), 'actual multi-account choice')
    allowed = o.modal('Allowed accounts')
    lists = [w for w in o.children(allowed) if isinstance(w, wx.ListBox)]
    o.require(len(lists) == 1 and lists[0].GetCount() == 2,
              'The actual allowed-account picker differs.')
    yield from o.tab_to(lists[0])
    o.press(wx.WXK_HOME)
    o.press(wx.WXK_DOWN)
    yield from o.tick('native allowed account caret')
    o.press(wx.WXK_SPACE)
    yield from o.tick('native allowed account check')
    verify_live_allowed_accounts(wx, lists[0], (1,))
    o.press(wx.WXK_RETURN)
    yield from o.wait(lambda: not o.shown(allowed), 'native allowed accounts accepted')
    yield from o.read_status(state['dialog'], SAVED, 'saved exact allowed account')
    yield from start_preference(2)
    yield from choose('Task', 0)
    yield from choose('Default account for a task', 1)
    yield from o.read_status(state['dialog'], SAVED, 'saved nonfirst default account')
    saved = preferences.load().preferences
    check('mode and nonfirst account persist without approval', saved.mode == 'HYBRID'
          and saved.allowed == (ProfileChoice.of(chosen),)
          and dict(saved.defaults)['llm'] == ProfileChoice.of(chosen)
          and len(peer.requests) == previous_requests
          and not (library.root / 'api-operations.sqlite').exists())

    yield from o.button(state['dialog'], 'Adapter capa&bilities')
    yield from read_heading(state['dialog'])
    manifest, = json.loads(o.named(state['dialog'], 'Connection status').GetValue().split('\n', 1)[1])
    check('versioned capability is passive and bound to selected account',
          manifest['schema'] == 'carr-provider-capability/1'
          and manifest['profile_fingerprint'] == chosen.fingerprint
          and not manifest['streaming'] and not manifest['remote_job_cancellation']
          and manifest['languages']['supported'] is None
          and manifest['languages']['quality_verified'] is False
          and len(peer.requests) == previous_requests)

    refused = destination / 'preferences-refused.txt'
    yield from default_task(refused, 'default task denial disclosure')
    o.press(wx.WXK_RETURN)
    yield from o.wait(lambda: o.modal('AI and API connections'), 'default No returns to real settings')
    check('default No causes no output or ledger', not refused.exists()
          and len(peer.requests) == previous_requests
          and not (library.root / 'api-operations.sqlite').exists()
          and not (library.root / 'api-task-reviews').exists())

    accepted = destination / 'preferences-accepted.txt'
    yield from default_task(accepted, 'default task approval disclosure')
    yes = o.consent_button(o.consent_controls(), affirmative=True)
    for _ in range(4):
        if o.native.GetFocus() == yes:
            break
        o.press(wx.WXK_TAB)
        yield from o.tick('explicit default-task Yes selection')
    o.require(o.native.GetFocus() == yes, 'The explicit default-task Yes is not focused.')
    o.mark('default task result')
    o.press(wx.WXK_RETURN)
    yield from o.wait(lambda: not frame.working and accepted.is_file(),
                      'actual default-task result publication', 20)
    check('approved default sends exactly one owned synthetic request',
          len(peer.requests) == previous_requests + 1 and not peer.errors
          and accepted.read_bytes() == context.answer.encode())
    result_text = ('Provider output saved' if report['language'] == 'en'
                   else 'Результат постачальника збережено')
    yield from o.wait(lambda: o.spoken('default task result', [result_text]),
                      'NVDA announces the actual default-task result')
    report.setdefault('speech_assertions', []).append(dict(name='default task result',
        events=o.speech_rows('default task result')))
    review_path, = (library.root / 'api-task-reviews').glob('*.json')
    review = json.loads(review_path.read_text(encoding='utf-8'))
    with closing(sqlite3.connect(library.root / 'api-operations.sqlite')) as connection:
        operations = connection.execute('SELECT id,job,state FROM operation').fetchall()
    verify_review(review, chosen, context.text, context.answer, operations,
                  request=ProviderRequest('llm', context.text), output=accepted.read_bytes())
    check('retained job policy matches the exact completed operation', True)
    yield from o.open_connections()
    check('ordinary reopen retains library defaults with no extra request',
          preferences.load().preferences == saved and len(peer.requests) == previous_requests + 1)
    reopened = destination / 'preferences-reopened-refused.txt'
    yield from default_task(reopened, 'reopened library default disclosure')
    o.press(wx.WXK_RETURN)
    yield from o.wait(lambda: o.modal('AI and API connections'),
                      'reopened library default denial returns to real settings')
    check('reopened default uses explicit library scope and needs new consent',
          not reopened.exists() and len(peer.requests) == previous_requests + 1
          and len(tuple((library.root / 'api-task-reviews').glob('*.json'))) == 1)

    # Exported JSON is fixture preparation through the actual public format.
    # All import selection, disclosure, denial and acceptance below are keys.
    profile_export = destination / 'preferences-import-fixture.json'
    exported = store.export_profiles()
    profile_export.write_text(json.dumps(exported, ensure_ascii=False), encoding='utf-8')
    o.require(len(exported['profiles']) == 2 and all(
        row['credential_ref'] is None for row in exported['profiles']),
        'The import fixture retained credential authority.')
    before_profiles = store.path.read_bytes()
    before_preferences = preferences.path.read_bytes()
    ledger_path = library.root / 'api-operations.sqlite'
    before_ledger = ledger_path.read_bytes()
    import_title = 'Review imported connection profiles'
    import_observations = []
    for accepted_import in (False, True):
        label = 'profile import acceptance' if accepted_import else 'profile import denial'
        yield from o.button(state['dialog'], '&Import profiles')
        o.mark(label)
        yield from o.file_dialog('Import profiles without API keys', profile_export,
                                 before_accept=lambda: o.review_mark(label))
        title = o.tr(import_title)
        yield from o.wait(lambda: o.window_text(o.native.GetForegroundWindow()) == title,
                          'actual credential-free profile import review')
        no = o.consent_button(o.consent_controls(import_title), affirmative=False)
        o.require(o.native.GetFocus() == no, 'Native profile import did not default to No.')
        disclosure = {}
        yield from o.wait(lambda: o.review_disclosure(label, title,
            [FIRST, CHOSEN, peer.endpoint], disclosure), 'NVDA reads exact imported profile review')
        report.setdefault('speech_assertions', []).append(dict(
            name=label, events=disclosure['events'], owned_hwnd=disclosure['owned_hwnd']))
        import_observations.append(disclosure['observation'])
        if accepted_import:
            yes = o.consent_button(o.consent_controls(import_title), affirmative=True)
            for _ in range(4):
                if o.native.GetFocus() == yes:
                    break
                o.press(wx.WXK_TAB)
                yield from o.tick('explicit import Yes selection')
            o.require(o.native.GetFocus() == yes, 'The exact profile-import Yes is not focused.')
        o.press(wx.WXK_RETURN)
        yield from o.wait(lambda: o.modal('AI and API connections'), 'import review closes to real settings')
        if not accepted_import:
            check('declined import leaves exact profiles and approvals unchanged',
                  store.path.read_bytes() == before_profiles
                  and preferences.path.read_bytes() == before_preferences
                  and ledger_path.read_bytes() == before_ledger
                  and len(peer.requests) == previous_requests + 1)
    import_status = o.tr('Imported {count} profiles. No requests were sent. '
        'Reconnect external accounts and review each task before running it.').format(count=2)
    yield from o.read_status(state['dialog'], import_status, 'credential-free import result')
    after_profiles = store.profiles()
    original_ids = {row.id for row in rows}
    added = [row for row in after_profiles if row.id not in original_ids]
    check('approved import creates fresh identities without authority or traffic',
          len(after_profiles) == 4 and len(added) == 2
          and all(row.credential_ref is None for row in added)
          and {row.name for row in added} == {FIRST, CHOSEN}
          and all(next(p for p in after_profiles if p.id == row.id) == row for row in rows)
          and preferences.path.read_bytes() == before_preferences
          and ledger_path.read_bytes() == before_ledger
          and len(peer.requests) == previous_requests + 1)
    yield from o.button(state['dialog'], 'Cl&ose')
    yield from o.wait(lambda: o.modal('AI and API connections') is None, 'preference settings close')
    check('original provider evidence remains immutable',
          json.dumps(report['provider_receipt'], sort_keys=True) == old_receipt)
    receipt = dict(status='PASS', actual_native_keys=True, owned_nvda=True,
        helper_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        checks=semantic, checks_added=len(report['checks']) - initial_count,
        mode='HYBRID', project='library', selected_profile_id=chosen.id,
        selected_profile_fingerprint=chosen.fingerprint, default_no=True,
        additional_requests=1, job_id=review['job_id'], operation_id=review['operation_id'],
        review_sha256=sha256(review_path.read_bytes()).hexdigest(),
        response_kind='owned_synthetic_loopback', real_model_inference='NOT_RUN',
        capability_schema=manifest['schema'], reopened=True,
        reopened_default_denied=True, profile_import=dict(status='PASS',
            fixture_initiation='ProfileStore.export_profiles', default_no=True,
            declined_unchanged=True, accepted_fresh_profiles=2, usable_credentials=False,
            approvals_imported=False, additional_requests=0,
            fixture_sha256=sha256(profile_export.read_bytes()).hexdigest(),
            disclosures=import_observations))
    report['provider_preferences_journey'] = receipt
    return receipt
