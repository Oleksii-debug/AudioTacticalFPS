"""Source contracts for the draft; native controls and model inference are NOT_RUN.

Real files and the real translation service below test only evidence/refusal
logic. The explicitly synthetic transport never runs inside the native probe.
"""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import ctypes
import importlib.util
import json
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]


def load_script(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PROBE = load_script('hymt_workstation_contracts', ROOT / 'scripts/windows_hymt3_workstation_smoke.py')
ORDINARY = load_script('hymt_original_runtime_contracts', ROOT / 'scripts/res09_local_runtime_probe.py')


def profile():
    from carr_library.providers import ProviderProfile
    return ProviderProfile('hymt-workstation', 'Source-contract account', 'libretranslate-local',
                           'http://127.0.0.1:18090', PROBE.FAMILY, ('translation',), local=True)


class SyntheticOnlyTransport:
    """Offline fixture responses: no server, socket, native observation or model."""
    def __init__(self):
        self.calls = []
        self.raw_response = json.dumps({'translatedText': 'Бібліотека відчиняється о дев’ятій.'},
                                       ensure_ascii=False).encode()

    def get(self, selected, route, headers, **options):
        assert selected.local and route == '/languages' and not headers
        self.calls.append('GET')
        return json.dumps([dict(code='en', name='English', targets=['uk']),
                           dict(code='uk', name='Українська', targets=['en'])],
                          ensure_ascii=False).encode()

    def post(self, selected, route, payload, headers, **options):
        assert selected.local and route == '/translate' and not headers
        self.calls.append('POST')
        assert json.loads(payload)['q'] == 'The library opens at nine.'
        return self.raw_response


def completed_job(root):
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
    from carr_library.assistant.translation_structure import capture_text
    from carr_library.providers import ProfileStore, ProviderGateway, BudgetLedger
    root = root.resolve(strict=True)
    app = LibraryApp(root / 'library')
    selected = profile()
    profiles = ProfileStore(app.root / 'api-connections.json')
    profiles.save(selected)
    transport = SyntheticOnlyTransport()
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), transport=transport)
    service = TranslationService(app.root, profiles=profiles, gateway=gateway)
    service.refresh_languages(selected, approval=language_approval(selected))
    source = 'The library opens at nine.'
    document = capture_text(source, title='Public source-contract fixture')
    approved = translation_approval(selected, source, 'en', 'uk', 0, structure=document)
    identity = service.submit(selected, source, 'en', 'uk', approval=approved,
                              title='Public source-contract fixture', structure=document)
    service.resume(identity)
    job = service.jobs.load(identity)
    translated = ''.join(row['text'] for row in job['receipts'])
    response = (sha256(transport.raw_response).hexdigest(), sha256(translated.encode()).hexdigest())
    return SimpleNamespace(app=app, selected=selected, service=service, transport=transport,
                           source=source, job=job, translated=translated, response=response)


class FlagCall:
    def __init__(self, value=0):
        self.value = value

    def __call__(self, *args):
        return self.value


class InputNative:
    def __init__(self, fail_at=None):
        self.user = SimpleNamespace(GetAsyncKeyState=FlagCall())
        self.c = ctypes
        self.calls = 0
        self.fail_at = fail_at

    def require_foreground(self, window):
        assert window == 10
        self.calls += 1
        if self.calls == self.fail_at:
            raise RuntimeError('Original foreground changed')


class InputSimulator:
    def __init__(self, release_error=False):
        self.events = []
        self.release_error = release_error

    def KeyDown(self, key):
        self.events.append(('down', key))
        return True

    def KeyUp(self, key):
        self.events.append(('up', key))
        return not self.release_error


def input_driver(*, fail_at=None, release_error=False):
    return SimpleNamespace(native=InputNative(fail_at),
                           wx=SimpleNamespace(), simulator=InputSimulator(release_error),
                           report={'keyboard': []})


class WorkstationContracts(unittest.TestCase):
    def test_prior_public_backend_remains_prior_not_this_native_execution(self):
        raw = (ROOT / PROBE.PRIOR_PATH).read_bytes()
        result = PROBE.prior_backend(raw)
        self.assertEqual(result['run'], 47211456501)
        self.assertEqual(result['scope'], 'PRIOR_BACKEND_ONLY_NOT_THIS_GUI_EXECUTION')
        changed = json.loads(raw)
        changed['application_posts'] = 46
        with self.assertRaisesRegex(AssertionError, 'proof changed'):
            PROBE.prior_backend(PROBE.encoded(changed))

    def test_actual_local_profile_identity_and_single_selection_are_required(self):
        selected = profile()
        self.assertIs(PROBE.checked_profile((selected,), selected.endpoint), selected)
        for profiles, endpoint in (((), selected.endpoint),
                                   ((selected, selected), selected.endpoint),
                                   ((selected,), 'http://127.0.0.1:18091'),
                                   ((replace(selected, model='unreviewed-label'),), selected.endpoint)):
            with self.subTest(profiles=profiles, endpoint=endpoint):
                with self.assertRaises(AssertionError):
                    PROBE.checked_profile(profiles, endpoint)

    def test_owned_prompt_requires_observed_scope_off_window_thread(self):
        expected = ['Endpoint: http://127.0.0.1:18090\nModel: ' + PROBE.FAMILY,
                    'No automatic retry or fallback will be made.']
        observed = {'status': 'OBSERVED', 'window_thread': False,
                    'text': expected[0].replace('\n', '\r\n') + '\r\n' + expected[1]}
        PROBE.assert_prompt(observed, expected)
        for changed in ({**observed, 'window_thread': True},
                        {**observed, 'status': 'ERROR'},
                        {**observed, 'text': observed['text'].replace('18090', '18091')},
                        {**observed, 'text': observed['text'].replace(expected[1], '')}):
            with self.subTest(changed=changed):
                with self.assertRaises(AssertionError):
                    PROBE.assert_prompt(changed, expected)

    def test_holding_support_uses_original_reader_and_exact_git_bytes(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve() / 'fixed.py'
            raw = b'# actual inert source\nVALUE = 7\n'
            path.write_bytes(raw)
            with ExitStack() as held:
                row = PROBE.hold_raw(held, path, PROBE.blob(raw))
                self.assertEqual(row[2], raw)
                self.assertFalse(row[1].closed)
                PROBE.recheck_held(row)
            self.assertTrue(row[1].closed)
            with ExitStack() as held:
                with self.assertRaisesRegex(AssertionError, 'support file changed'):
                    PROBE.hold_raw(held, path, '0' * 40)

    def test_same_fd_recheck_detects_changed_bytes_after_buffer_was_primed(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve() / 'held.txt'
            raw = b'A' * 8192
            path.write_bytes(raw)
            with path.open('rb') as stream:
                self.assertEqual(stream.read(1), b'A')
                # Same-length mutation remains wrong even if a platform delays
                # its metadata view and the BufferedReader already cached A.
                path.write_bytes(b'B' * len(raw))
                with self.assertRaisesRegex(AssertionError, 'Held public bytes changed'):
                    PROBE.recheck_held((path, stream, raw))
                self.assertEqual(stream.tell(), 0)

    def test_receipt_is_exclusive_and_has_no_nonfinite_values(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve() / 'receipt.json'
            PROBE.write_new(path, {'status': 'NOT_RUN', 'title': 'Україна'})
            original = path.read_bytes()
            with self.assertRaises(FileExistsError):
                PROBE.write_new(path, {'status': 'PASS'})
            self.assertEqual(path.read_bytes(), original)
            with self.assertRaises(ValueError):
                PROBE.write_new(path.with_name('invalid.json'), {'value': float('nan')})
            self.assertFalse(path.with_name('invalid.json').exists())

    def test_real_job_receipt_and_ledger_match_the_observed_display(self):
        with TemporaryDirectory() as temporary:
            fixture = completed_job(Path(temporary))
            operations = fixture.service.gateway.ledger.report(fixture.job['id'])
            self.assertEqual(PROBE.check_completed(
                fixture.job, fixture.selected, fixture.source, 'en', 'uk',
                fixture.translated, fixture.response, operations), fixture.translated)
            self.assertEqual(fixture.job['schema'], 'carr-translation-job/6')
            self.assertEqual(fixture.transport.calls, ['GET', 'POST'])

    def test_changed_wire_hash_or_display_cannot_borrow_a_valid_job(self):
        with TemporaryDirectory() as temporary:
            fixture = completed_job(Path(temporary))
            operations = fixture.service.gateway.ledger.report(fixture.job['id'])
            for displayed, response in ((fixture.translated + ' fabricated', fixture.response),
                                        (fixture.translated, ('0' * 64, fixture.response[1]))):
                with self.subTest(displayed=displayed, response=response):
                    with self.assertRaises(AssertionError):
                        PROBE.check_completed(fixture.job, fixture.selected, fixture.source, 'en', 'uk',
                                              displayed, response, operations)
            changed = deepcopy(operations)
            changed[0]['job'] = 'f' * 32
            with self.assertRaises(AssertionError):
                PROBE.check_completed(fixture.job, fixture.selected, fixture.source, 'en', 'uk',
                                      fixture.translated, fixture.response, changed)

    def test_real_six_file_export_and_original_provenance_validator(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            fixture = completed_job(root)
            destination = root / 'export'
            fixture.service.export(fixture.job['id'], destination)
            observed = PROBE.check_export(destination, fixture.job, ORDINARY)
            self.assertEqual(set(observed['files']), PROBE.FILES)
            self.assertEqual((destination / 'original.txt').read_bytes(), fixture.source.encode())
            self.assertEqual(fixture.transport.calls, ['GET', 'POST'])
            (destination / 'foreign.txt').write_bytes(b'not part of this export')
            with self.assertRaisesRegex(AssertionError, 'missing or extra'):
                PROBE.check_export(destination, fixture.job, ORDINARY)

    def test_rehashed_structured_derivative_cannot_change_accepted_job_meaning(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            fixture = completed_job(root)
            destination = root / 'export'
            fixture.service.export(fixture.job['id'], destination)
            path = destination / 'structured-translation.json'
            value = json.loads(path.read_bytes())
            value['documents'][0]['sections'][0]['translated'] = 'Changed after the job'
            path.write_bytes(PROBE.encoded(value))
            proof_path = destination / 'translation-provenance.json'
            proof = json.loads(proof_path.read_bytes())
            proof['files'][path.name] = sha256(path.read_bytes()).hexdigest()
            proof_path.write_bytes(PROBE.encoded(proof))
            with self.assertRaisesRegex(RuntimeError, 'Structured derivative disagrees'):
                PROBE.check_export(destination, fixture.job, ORDINARY)

    def test_native_key_pair_has_exact_reverse_release_order(self):
        driver = input_driver()
        PROBE.Workstation.key(driver, 10, 9, (16,))
        self.assertEqual(driver.simulator.events, [('down', 16), ('down', 9), ('up', 9), ('up', 16)])
        self.assertEqual(len(driver.report['keyboard']), 1)

    def test_foreground_failure_releases_only_introduced_modifier_and_keeps_primary(self):
        driver = input_driver(fail_at=3, release_error=True)
        with self.assertRaisesRegex(RuntimeError, 'Original foreground changed') as observed:
            PROBE.Workstation.key(driver, 10, 9, (16,))
        self.assertEqual(driver.simulator.events, [('down', 16), ('up', 16)])
        self.assertIn('Owned key release', observed.exception.__notes__[0])
        self.assertEqual(driver.report['keyboard'], [])

    def test_external_held_modifier_refuses_all_native_input(self):
        driver = input_driver()
        driver.native.user.GetAsyncKeyState.value = 0x8000
        with self.assertRaisesRegex(AssertionError, 'held external modifier'):
            PROBE.Workstation.key(driver, 10, 9)
        self.assertEqual(driver.simulator.events, [])

    def test_primary_failure_does_not_skip_later_source_installed_or_byte_checks(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            path = root / 'held.txt'
            raw = b'Original held content'
            path.write_bytes(raw)
            calls = []
            original = RuntimeError('Original native failure')
            def source(*args):
                calls.append('source')
                raise ValueError('changed source')
            def installation(*args):
                calls.append('installed')
                return {'manifest': True}, {'installed': True}
            def origins(*args):
                calls.append('origins')
                return {'carr_library': {'path': 'fixture'}}
            identity = SimpleNamespace(source_identity=source, installed_identity=installation,
                                       loaded_origins=origins)
            args = SimpleNamespace(source_commit='c' * 40, source_tree='d' * 40,
                                   bundle_manifest_sha256='e' * 64)
            with path.open('rb') as stream:
                path.write_bytes(b'Changed held content')
                report = {}
                actual = PROBE.final_readbacks(original, identity, args, root, root,
                    {'source': True}, {'manifest': True}, {'installed': True},
                    [(path, stream, raw)], report)
            self.assertIs(actual, original)
            self.assertEqual(calls, ['source', 'installed', 'origins'])
            self.assertTrue(report['installed_after_equal'])
            self.assertFalse(report['source_and_installed_after_equal'])
            self.assertEqual(len(original.__notes__), 2)
            self.assertIn('Source readback', original.__notes__[0])
            self.assertIn('Held bytes held.txt', original.__notes__[1])

    def test_readback_failure_is_a_failure_even_without_a_native_error(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            error = ValueError('Actual installed inventory changed')
            def installation(*args):
                raise error
            identity = SimpleNamespace(
                source_identity=lambda *args: {'same': True},
                installed_identity=installation, loaded_origins=lambda *args: {})
            args = SimpleNamespace(source_commit='c' * 40, source_tree='d' * 40,
                                   bundle_manifest_sha256='e' * 64)
            report = {}
            actual = PROBE.final_readbacks(None, identity, args, root, root,
                {'same': True}, {'manifest': True}, {'installed': True}, [], report)
            self.assertIs(actual, error)
            self.assertTrue(report['source_after_equal'])
            self.assertFalse(report['source_and_installed_after_equal'])

    def test_failure_cleanup_never_closes_owner_beneath_live_translation(self):
        class Dialog:
            def GetParent(self): return frame
            def IsShown(self): return True
            def GetHandle(self): return 20
        close_calls, keys, focus = [], [], [100]
        frame = SimpleNamespace(working=False, executor=SimpleNamespace(_threads=[]))
        frame.Close = lambda: close_calls.append('frame')
        translation = Dialog()
        user = SimpleNamespace(GetForegroundWindow=lambda: 30)
        native = SimpleNamespace(user=user, text=lambda handle: 'Approve exact text transfer',
                                 chooser=lambda owner, title: 30, focus=lambda: focus[0])
        driver = PROBE.Workstation.__new__(PROBE.Workstation)
        driver.frame, driver.translation = frame, translation
        driver.native = native
        driver.modules = {'native': SimpleNamespace(native_consent_buttons=lambda n, h: (100, 101))}
        driver.wx = SimpleNamespace(Dialog=Dialog, GetTopLevelWindows=lambda: [translation],
                                    WXK_TAB=9, WXK_SPACE=32, WXK_ESCAPE=27)
        driver.t = lambda value: value
        driver.key = lambda window, key: keys.append((window, key))
        driver.cleanup_keys, driver.cleanup_deadline = set(), float('inf')
        driver.modal_calls, driver.threads = [{'returned': False}], []
        driver.report = {}
        driver.app = SimpleNamespace(ExitMainLoop=lambda: close_calls.append('loop'))
        driver.restore_clipboard = lambda: close_calls.append('clipboard')
        driver.cleanup_tick()
        driver.cleanup_tick()
        self.assertEqual(keys, [(30, 9)])
        self.assertEqual(close_calls, [])
        focus[0] = 101
        driver.cleanup_tick()
        driver.cleanup_tick()
        self.assertEqual(keys, [(30, 9), (30, 32)])
        self.assertEqual(close_calls, [])

    def test_cleanup_waits_actual_modal_return_before_closing_owner(self):
        close_calls = []
        frame = SimpleNamespace(working=False, executor=SimpleNamespace(_threads=[]),
                                GetHandle=lambda: 10, Close=lambda: close_calls.append('frame'))
        driver = PROBE.Workstation.__new__(PROBE.Workstation)
        driver.frame = frame
        driver.wx = SimpleNamespace(GetTopLevelWindows=lambda: [], Dialog=object)
        driver.native = SimpleNamespace(user=SimpleNamespace(IsWindow=lambda hwnd: True))
        driver.cleanup_deadline = float('inf')
        driver.modal_calls = [{'returned': False}]
        driver.threads, driver.report = [], {}
        driver.app = SimpleNamespace(ExitMainLoop=lambda: close_calls.append('loop'))
        driver.cleanup_tick()
        self.assertEqual(close_calls, [])
        driver.modal_calls[0]['returned'] = True
        driver.cleanup_tick()
        self.assertEqual(close_calls, ['frame'])


    def test_settled_or_unstarted_owner_never_leaves_a_pending_lifetime(self):
        original = list(PROBE._PENDING_LIFETIMES)
        stopped = threading.Event()
        returned = threading.Event()
        def worker():
            stopped.wait(5)
            returned.set()
        thread = threading.Thread(target=worker, name='inert-workstation-owned-thread')
        thread.start()
        self.assertTrue(PROBE.settle_owner_thread(thread, True, stopped, {}, {}))
        self.assertTrue(returned.is_set())
        self.assertFalse(thread.is_alive())
        never_started = threading.Thread(target=lambda: None)
        # Mirrors a start() failure: join on an unstarted Thread would raise,
        # so the observer-restoration path must remain reachable.
        self.assertTrue(PROBE.settle_owner_thread(never_started, False, stopped, {}, {}))
        self.assertEqual(PROBE._PENDING_LIFETIMES, original)

    def test_unsettled_actual_thread_keeps_event_stream_and_input_handle_alive(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            original = b'Pinned inert source remains readable'
            source = root / 'source.py'
            source.write_bytes(original)
            release, entered, stopped = threading.Event(), threading.Event(), threading.Event()
            observed, join_budgets = [], []
            observer = (root / 'events.log').open('xb', buffering=0)
            stack = ExitStack()
            held = stack.enter_context(source.open('rb'))
            def worker():
                entered.set()
                release.wait(5)
                observed.append(held.read())
                observer.write(b'original worker completed\n')
            actual = threading.Thread(target=worker, name='inert-retained-observation')
            actual.start()
            self.assertTrue(entered.wait(2))
            class Boundary:
                # Source-contract injection only: do not spend the production
                # sixty seconds to demonstrate an unconfirmed join.
                def join(self, timeout):
                    join_budgets.append(timeout)
                    actual.join(timeout=0)
                def is_alive(self):
                    return actual.is_alive()
            before = len(PROBE._PENDING_LIFETIMES)
            lifetime = dict(thread=actual, event_stream=observer)
            report = {}
            try:
                self.assertFalse(PROBE.settle_owner_thread(Boundary(), True, stopped, lifetime, report))
                self.assertEqual(join_budgets, [60])
                self.assertTrue(stopped.is_set())
                self.assertIs(PROBE._PENDING_LIFETIMES[-1], lifetime)
                lifetime['held_inputs'] = stack.pop_all()
                stack.close()
                self.assertFalse(held.closed)
                self.assertFalse(observer.closed)
                self.assertEqual(report['cleanup'], 'UNCONFIRMED_REQUIRES_OUTER_OWNED_PROCESS_STOP')
                release.set()
                actual.join(2)
                self.assertFalse(actual.is_alive())
                self.assertEqual(observed, [original])
                self.assertEqual((root / 'events.log').read_bytes(), b'original worker completed\n')
            finally:
                release.set()
                actual.join(2)
                stack.close()
                if 'held_inputs' in lifetime:
                    lifetime['held_inputs'].close()
                observer.close()
                del PROBE._PENDING_LIFETIMES[before:]
            self.assertTrue(held.closed)


if __name__ == '__main__':
    unittest.main()
