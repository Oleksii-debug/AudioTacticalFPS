"""Added real keyboard/NVDA provider-preference journey on owned fixtures.

The host retains its original connection, consent and lifetime observations.
This separate stage selects actual saved accounts through ordinary dialogs;
its approved default task and connection Test use the host's exact synthetic peer.
"""
from contextlib import closing, contextmanager
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from threading import Lock


FIRST = 'First preference account'
CHOSEN = 'Chosen preference account'
SAVED = 'Connection preferences saved. No task or network access was approved.'
CAPTION = 'Installed adapter capabilities; model quality and provider rights require separate review.'
REMOTE = 'Explicit remote review account'
TEST_NOTICE = ('Connection test: this is a real provider operation and may incur a charge. '
               'It is not a free credential-only check.')


def verify_test_request(path, headers, raw, model):
    """The extra fixture admits only the production constant, never task text."""
    from carr_library.ui.provider_request_input import TEST_TEXT

    def unique(items):
        value = {}
        for key, item in items:
            if key in value:
                raise AssertionError('The connection Test repeated a request field.')
            value[key] = item
        return value

    if not (path == '/v1/chat/completions' and type(raw) is bytes and 0 < len(raw) < 8192
            and not any(key.lower() in {'authorization', 'x-api-key', 'xi-api-key',
                        'x-goog-api-key', 'cookie'} for key in headers)
            and json.loads(raw, object_pairs_hook=unique) == {'model': model, 'stream': False,
                'messages': [{'role': 'user', 'content': TEST_TEXT}]}):
        raise AssertionError('The connection Test differs from its exact credential-free fixture.')


@contextmanager
def connection_test_response(peer, profile, answer):
    """Select one exact response on the existing listener, then restore it."""
    original = peer.server.RequestHandlerClass
    records, lock = [], Lock()

    class Handler(original):
        def do_POST(self):
            try:
                if self.client_address[0] != '127.0.0.1':
                    raise AssertionError('The connection Test peer is not numeric loopback.')
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length < 8192:
                    raise AssertionError('The connection Test exceeded its request byte bound.')
                raw = self.rfile.read(length)
                verify_test_request(self.path, self.headers, raw, profile.model)
                response = json.dumps({'choices': [{'message': {'content': answer},
                    'finish_reason': 'stop'}]}, separators=(',', ':')).encode('utf-8')
                with lock:
                    if records:
                        raise AssertionError('An extra connection Test request reached the owned peer.')
                    record = dict(path=self.path, request_utf8=raw.decode('utf-8'),
                        request_sha256=sha256(raw).hexdigest(), bytes=len(raw),
                        response_utf8=response.decode('utf-8'), response_sha256=sha256(response).hexdigest(),
                        credential_headers=False, fixture='owned-connection-test')
                    records.append(record)
                    peer.requests.append(dict(record))
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(response)))
                self.send_header('Connection', 'close')
                self.end_headers()
                self.wfile.write(response)
            except BaseException as error:
                peer.errors.append('Owned connection Test: ' + type(error).__name__ + ': ' + str(error))
            finally:
                self.close_connection = True

    peer.server.RequestHandlerClass = Handler
    try:
        yield records
    finally:
        unchanged = peer.server.RequestHandlerClass is Handler
        peer.server.RequestHandlerClass = original
        if not unchanged:
            raise AssertionError('The owned connection Test response handler changed.')


def test_authority(root):
    """Observe existing task authority without creating or migrating a ledger."""
    root = Path(root)
    files = {}
    for relative in ('api-task-reviews', 'state/provider-jobs'):
        folder = root / relative
        if folder.is_dir():
            for path in folder.iterdir():
                if path.is_file() and not path.name.startswith('.'):
                    files[path.relative_to(root).as_posix()] = sha256(path.read_bytes()).hexdigest()
    ledger = None
    path = root / 'api-operations.sqlite'
    if path.exists():
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            ledger = (db.execute('SELECT * FROM approval ORDER BY id').fetchall(),
                      db.execute('SELECT * FROM operation ORDER BY id').fetchall())
    return dict(files=files, ledger=ledger)


def verify_test_completion(profile, request, wire, review, operations, record, *,
                           retained_raw, retained_artifact, output, answer, root, output_path):
    """Bind the actual Test wire, one completed approval and retained result."""
    from carr_library.ui.provider_request_input import TEST_TEXT

    raw = wire['response_utf8'].encode('utf-8')
    sent = wire['request_utf8'].encode('utf-8')
    verify_test_request(wire['path'], {}, sent, profile.model)
    expected_raw = json.dumps({'choices': [{'message': {'content': answer},
        'finish_reason': 'stop'}]}, separators=(',', ':')).encode('utf-8')
    if not (profile.local and profile.credential_ref is None and request.text == TEST_TEXT
            and request.capability == 'llm' and wire['credential_headers'] is False
            and wire['request_sha256'] == sha256(sent).hexdigest() and wire['bytes'] == len(sent)
            and raw == expected_raw and wire['response_sha256'] == sha256(raw).hexdigest()
            and review['schema'] == 'carr-provider-task-review/1'
            and review['project'] == 'library' and review['mode'] == 'LOCAL_ONLY'
            and review['call_approval_mode'] == 'LOCAL_ONLY' and review['explicit_override'] is True
            and review['allowed_profiles'] == [{'id': profile.id, 'fingerprint': profile.fingerprint}]
            and review['request_hashes'] == [request.fingerprint(profile)]
            and review['max_calls'] == 1 and review['budget_micros'] == 0
            and review['capability'] == 'llm' and review['billed_cost'] == 'unknown'
            and review['capability_manifest']['profile_fingerprint'] == profile.fingerprint
            and operations == [(review['operation_id'], review['job_id'], request.fingerprint(profile),
                                0, 'complete', sha256(raw).hexdigest())]):
        raise AssertionError('The connection Test wire, review or completed operation differs.')
    context, receipt = record['context'], record['receipt']
    if not (context['operation'] == review['operation_id']
            and context['root'] == review['library_root'] == str(Path(root).absolute())
            and context['output'] == record['published'] == str(Path(output_path).absolute())
            and context['profile'] == dict(id=profile.id, name=profile.name, provider=profile.provider,
                endpoint=profile.endpoint, model=profile.model, local=True, fingerprint=profile.fingerprint)
            and context['request_hash'] == request.fingerprint(profile)
            and context['request'] == dict(capability='llm', size_bytes=len(TEST_TEXT.encode()),
                                          data_sha256=sha256(TEST_TEXT.encode()).hexdigest(), rights_confirmed=None)
            and context['approval'] == dict(job_id=review['job_id'], profile_fingerprint=profile.fingerprint,
                request_hashes=review['request_hashes'], budget_micros=0, max_calls=1,
                mode='LOCAL_ONLY', currency='USD', allow_loopback=True)
            and context['estimate_micros'] == 0 and record['state'] == record['recorded_state'] == 'complete'
            and record['original_ledger'] is True and record['can_reconcile'] is False
            and receipt is not None and receipt['billed_cost'] == 'unknown'
            and receipt['raw_sha256'] == sha256(raw).hexdigest() and receipt['raw_size'] == len(raw)
            and receipt['artifact_sha256'] == sha256(answer.encode()).hexdigest()
            and receipt['artifact_size'] == len(answer.encode())
            and retained_raw == raw and retained_artifact == output == answer.encode()):
        raise AssertionError('The connection Test history or retained output differs.')
    return dict(job_id=review['job_id'], operation_id=review['operation_id'],
        request_sha256=wire['request_sha256'], task_fingerprint=request.fingerprint(profile),
        data_sha256=sha256(TEST_TEXT.encode()).hexdigest(), raw_sha256=sha256(raw).hexdigest(),
        output_sha256=sha256(output).hexdigest(), completed_history=True)


def run_connection_test(context, profile, choose, check, preferences):
    """Use ordinary Test No/Yes after the unchanged preference sequence."""
    from carr_library.provider_history import ProviderHistory, result_names
    from carr_library.providers import ProviderRequest
    from carr_library.ui.provider_request_input import TEST_TEXT

    wx, o, frame, root = context.wx, context.o, context.frame, Path(context.library.root)
    peer, state, report = context.peer, context.state, context.report
    previous_requests = len(peer.requests)
    original_requests = json.dumps(peer.requests, sort_keys=True)
    preference_bytes = preferences.path.read_bytes()
    history = ProviderHistory(root)
    old_history = history.records()
    reviews = root / 'api-task-reviews'
    old_reviews = {p.name: p.read_bytes() for p in reviews.glob('*.json')}

    def operations():
        with closing(sqlite3.connect((root / 'api-operations.sqlite').resolve().as_uri() + '?mode=ro', uri=True)) as db:
            return db.execute('SELECT id,job,request_hash,estimate_micros,state,output_sha256 '
                              'FROM operation ORDER BY rowid').fetchall()

    old_operations = operations()
    before = test_authority(root)
    profile_list = o.named(state['dialog'], 'Saved provider accounts')
    index = next(i for i, p in enumerate(state['dialog'].rows) if p.id == profile.id)
    yield from o.tab_to(profile_list)
    o.press(wx.WXK_HOME)
    for _ in range(index):
        o.press(wx.WXK_DOWN)
        yield from o.tick('select the exact local connection Test account')
    o.require(state['dialog'].selected() == profile, 'Connection Test selected another account.')
    disclosures = []
    with connection_test_response(peer, profile, context.answer) as wire:
        for approved in (False, True):
            label = 'connection Test approval' if approved else 'connection Test denial'
            path = Path(context.destination) / ('connection-test-accepted.txt' if approved
                                                else 'connection-test-refused.txt')
            yield from o.button(state['dialog'], 'Test co&nnection')
            yield from choose('Task', 0)
            yield from o.text_dialog('Approved estimated cost', '0')
            o.mark(label)
            yield from o.file_dialog('Choose a new result file', path,
                                     before_accept=lambda: o.review_mark(label))
            title = o.tr('Approve task data and estimated cost')
            yield from o.wait(lambda: o.window_text(o.native.GetForegroundWindow()) == title,
                              'ordinary Test reviews its exact synthetic data and cost')
            no = o.consent_button(o.consent_controls(), affirmative=False)
            yield from o.wait(lambda: o.native.GetFocus() == no,
                              'ordinary Test consent initializes on No')
            disclosure = {}
            parts = ['LOCAL_ONLY', profile.name, peer.endpoint, TEST_TEXT,
                     sha256(TEST_TEXT.encode()).hexdigest(), o.tr(TEST_NOTICE)]
            yield from o.wait(lambda: o.review_disclosure(label, title, parts, disclosure),
                              'NVDA announces the actual Test input, digest and charge warning')
            o.require(int(o.native.GetForegroundWindow()) == disclosure['owned_hwnd']
                      and o.window_text(disclosure['owned_hwnd']) == title
                      and o.native.GetFocus() == no,
                      'The exact default-No Test focus changed during its disclosure.')
            check('connection Test remains inert until its exact Yes',
                  not wire and not path.exists() and not frame.working
                  and len(peer.requests) == previous_requests
                  and test_authority(root) == before
                  and preferences.path.read_bytes() == preference_bytes)
            report.setdefault('speech_assertions', []).append(dict(name=label,
                events=disclosure['events'], owned_hwnd=disclosure['owned_hwnd']))
            disclosures.append(dict(name=label, required_parts=[title, *parts],
                                    observation=disclosure['observation']))
            if approved:
                yes = o.consent_button(o.consent_controls(), affirmative=True)
                for _ in range(4):
                    if o.native.GetFocus() == yes:
                        break
                    o.press(wx.WXK_TAB)
                    yield from o.tick('explicit ordinary connection Test Yes selection')
                o.require(o.native.GetFocus() == yes, 'The actual connection Test Yes is not focused.')
                o.mark('connection Test result')
            o.press(wx.WXK_RETURN)
            if not approved:
                yield from o.wait(lambda: o.modal('AI and API connections'),
                                  'default No returns from Test to actual Settings')
                check('connection Test default No creates no request, output, review or history',
                      not path.exists() and not wire and len(peer.requests) == previous_requests
                      and test_authority(root) == before
                      and preferences.path.read_bytes() == preference_bytes)
            else:
                yield from o.wait(lambda: not frame.working and path.is_file(),
                                  'ordinary connection Test publishes its one result', 20)
                result_text = ('Provider output saved' if report['language'] == 'en'
                               else 'Результат постачальника збережено')
                yield from o.wait(lambda: o.spoken('connection Test result', [result_text]),
                                  'NVDA announces actual connection Test completion')
                report.setdefault('speech_assertions', []).append(dict(name='connection Test result',
                    events=o.speech_rows('connection Test result')))
        o.require(len(wire) == 1 and len(peer.requests) == previous_requests + 1 and not peer.errors,
                  'Ordinary Test did not complete exactly one owned synthetic request.')

    after_reviews = {p.name: p.read_bytes() for p in reviews.glob('*.json')}
    new_review, = [name for name in after_reviews if name not in old_reviews]
    review = json.loads(after_reviews[new_review])
    after_history = history.records()
    old_ids = {row['context']['operation'] for row in old_history}
    record, = [row for row in after_history if row['context']['operation'] not in old_ids]
    after_operations = operations()
    old_operation_ids = {row[0] for row in old_operations}
    new_operations = [row for row in after_operations if row[0] not in old_operation_ids]
    raw_name, _ = result_names(review['operation_id'])
    result = verify_test_completion(profile, ProviderRequest('llm', TEST_TEXT), wire[0], review,
        new_operations, record, retained_raw=(history.folder / raw_name).read_bytes(),
        retained_artifact=history.artifact(review['operation_id']), output=path.read_bytes(),
        answer=context.answer, root=root, output_path=path)
    check('connection Test completes one exact recorded operation and preserves earlier evidence',
          len(after_reviews) == len(old_reviews) + 1
          and all(after_reviews.get(name) == raw for name, raw in old_reviews.items())
          and [row for row in after_history if row['context']['operation'] in old_ids] == old_history
          and [row for row in after_operations if row[0] in old_operation_ids] == old_operations
          and json.dumps(peer.requests[:previous_requests], sort_keys=True) == original_requests
          and preferences.path.read_bytes() == preference_bytes)
    yield from o.open_connections()
    return dict(result, status='PASS', default_no=True, declined_unchanged=True,
        additional_requests=1, mode='LOCAL_ONLY', selected_profile_id=profile.id,
        selected_profile_fingerprint=profile.fingerprint, wire=wire[0], disclosures=disclosures,
        review_sha256=sha256(after_reviews[new_review]).hexdigest(),
        history_context_sha256=record['context_sha256'], saved_preferences_unchanged=True,
        response_kind='owned_synthetic_loopback', real_model_inference='NOT_RUN')


def verify_capability(manifest, profile):
    """Use the elected nested record, never the older provisional flat schema."""
    if not (manifest['schema'] == 'carr-provider-capability/1'
            and manifest['profile_fingerprint'] == profile.fingerprint
            and not manifest['execution']['response_streaming']
            and not manifest['execution']['provider_cancel_endpoint']
            and manifest['languages']['supported'] is None
            and manifest['languages']['quality_verified'] is False
            and manifest['authorization']['manifest_grants_permission'] is False):
        raise AssertionError('The selected capability record is not the passive installed contract.')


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
    task_disclosures = []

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
        yield from o.wait(lambda: o.native.GetFocus() == no,
                          'the actual default-task confirmation initializes on No')
        o.require(o.native.GetFocus() == no, 'The real default-task consent did not default to No.')
        # The host installs the same exact owned/fresh NVDA disclosure observer
        # used by the qualified translation handoff. Native TaskDialog
        # body text is not reliably exposed by Win32 GetWindowText.
        disclosure = {}
        yield from o.wait(lambda: o.review_disclosure(label, title,
            ['HYBRID', chosen.name, peer.endpoint], disclosure),
            'NVDA announces current exact default-task policy and account')
        report.setdefault('speech_assertions', []).append(dict(name=label,
            events=disclosure['events'], owned_hwnd=disclosure['owned_hwnd']))
        task_disclosures.append(dict(name=label, required_parts=[title, 'HYBRID', chosen.name, peer.endpoint],
                                     observation=disclosure['observation']))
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
    verify_capability(manifest, chosen)
    check('versioned capability is passive and bound to selected account',
          len(peer.requests) == previous_requests)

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
        yield from o.wait(lambda: o.native.GetFocus() == no,
                          'the actual imported-profile confirmation initializes on No')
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
    def confirmation(label, title, parts, *, accept):
        native_title = o.tr(title)
        yield from o.wait(lambda: o.window_text(o.native.GetForegroundWindow()) == native_title,
                          'actual preference confirmation: ' + title)
        controls = o.consent_controls(title)
        no = o.consent_button(controls, affirmative=False)
        yield from o.wait(lambda: o.native.GetFocus() == no,
                          'the actual task-override confirmation initializes on No')
        o.require(o.native.GetFocus() == no, 'The preference confirmation did not default to No.')
        disclosure = {}
        yield from o.wait(lambda: o.review_disclosure(label, native_title, parts, disclosure),
                          'NVDA announces current preference review: ' + label)
        report.setdefault('speech_assertions', []).append(dict(
            name=label, events=disclosure['events'], owned_hwnd=disclosure['owned_hwnd']))
        if accept:
            yes = o.consent_button(controls, affirmative=True)
            for _ in range(4):
                if o.native.GetFocus() == yes:
                    break
                o.press(wx.WXK_TAB)
                yield from o.tick('explicit preference Yes selection')
            o.require(o.native.GetFocus() == yes, 'The reviewed preference Yes was not focused.')
        else:
            o.require(int(o.native.GetForegroundWindow()) == disclosure['owned_hwnd']
                      and o.window_text(disclosure['owned_hwnd']) == native_title,
                      'The declined preference review lost its exact owned dialog.')
            no = o.consent_button(o.consent_controls(title), affirmative=False)
            o.require(o.native.GetFocus() == no,
                      'The exact default-No focus changed while its disclosure was observed.')
        o.press(wx.WXK_RETURN)
        return disclosure['observation']

    # This remote account is an authored, credential-free refusal fixture.
    # Its endpoint is never contacted: all native task approvals below are No.
    remote = replace(chosen, id='native-remote-review', name=REMOTE,
                     endpoint='https://example.com/v1', local=False, credential_ref=None)
    store.save(remote)
    yield from o.open_connections()
    yield from start_preference(0)
    yield from choose('Task network mode', 0)
    yield from o.read_status(state['dialog'], SAVED, 'saved LOCAL ONLY preference')
    local_only_bytes = preferences.path.read_bytes()
    before_reviews = {p.name: p.read_bytes() for p in (library.root / 'api-task-reviews').glob('*.json')}
    before_ledger = ledger_path.read_bytes()
    profile_list = o.named(state['dialog'], 'Saved provider accounts')
    index = next(i for i, p in enumerate(state['dialog'].rows) if p.id == remote.id)
    yield from o.tab_to(profile_list)
    o.press(wx.WXK_HOME)
    for _ in range(index):
        o.press(wx.WXK_DOWN)
        yield from o.tick('select explicit remote refusal fixture')
    o.require(state['dialog'].selected() == remote, 'The native override selected another account.')
    yield from o.button(state['dialog'], 'Run a re&viewed task')
    yield from choose('Task', 0)
    yield from choose('Mode override for this task only', 0)
    yield from o.read_status(state['dialog'],
        'LOCAL ONLY blocks remote accounts. Explicitly review a task mode override.',
        'LOCAL ONLY refuses the selected remote account')
    check('LOCAL ONLY refusal creates no task, request or saved mode change',
          preferences.path.read_bytes() == local_only_bytes
          and ledger_path.read_bytes() == before_ledger
          and len(peer.requests) == previous_requests + 1)

    override_output = destination / 'preferences-task-override-refused.txt'
    yield from o.button(state['dialog'], 'Run a re&viewed task')
    yield from choose('Task', 0)
    yield from choose('Mode override for this task only', 1)
    yield from o.text_dialog('Task data', context.text, multiline=True)
    yield from o.text_dialog('Approved estimated cost', '0')
    label = 'explicit one-task remote override disclosure'
    o.mark(label)
    yield from o.file_dialog('Choose a new result file', override_output,
                             before_accept=lambda: o.review_mark(label))
    override_disclosure = yield from confirmation(label, 'Approve task data and estimated cost',
        ['APPROVED_REMOTE', REMOTE, remote.endpoint], accept=False)
    yield from o.wait(lambda: o.modal('AI and API connections'), 'declined override returns to settings')
    check('explicit task override remains separate from saved LOCAL ONLY and requires Yes',
          preferences.path.read_bytes() == local_only_bytes
          and ledger_path.read_bytes() == before_ledger
          and {p.name: p.read_bytes() for p in (library.root / 'api-task-reviews').glob('*.json')} == before_reviews
          and not override_output.exists() and len(peer.requests) == previous_requests + 1)
    test_receipt = yield from run_connection_test(context, chosen, choose, check, preferences)
    yield from o.button(state['dialog'], 'Cl&ose')
    yield from o.wait(lambda: o.modal('AI and API connections') is None, 'override settings close')

    check('original provider evidence remains immutable',
          json.dumps(report['provider_receipt'], sort_keys=True) == old_receipt)
    receipt = dict(status='PASS', actual_native_keys=True, owned_nvda=True,
        helper_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        checks=semantic, checks_added=len(report['checks']) - initial_count,
        mode='HYBRID', project='library', selected_profile_id=chosen.id,
        selected_profile_fingerprint=chosen.fingerprint, default_no=True,
        additional_requests=2, default_task_requests=1, connection_test=test_receipt,
        job_id=review['job_id'], operation_id=review['operation_id'],
        review_sha256=sha256(review_path.read_bytes()).hexdigest(),
        response_kind='owned_synthetic_loopback', real_model_inference='NOT_RUN',
        capability_schema=manifest['schema'], reopened=True, task_disclosures=task_disclosures,
        task_override=dict(status='PASS', saved_mode='LOCAL_ONLY', selected_mode='APPROVED_REMOTE',
            exact_profile_id=remote.id, default_no=True, declined_unchanged=True,
            additional_requests=0, disclosure=override_disclosure),
        reopened_default_denied=True, profile_import=dict(status='PASS',
            fixture_initiation='ProfileStore.export_profiles', default_no=True,
            declined_unchanged=True, accepted_fresh_profiles=2, usable_credentials=False,
            approvals_imported=False, additional_requests=0,
            fixture_sha256=sha256(profile_export.read_bytes()).hexdigest(),
            disclosures=import_observations))
    report['provider_preferences_journey'] = receipt
    return receipt
