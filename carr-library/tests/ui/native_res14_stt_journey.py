"""Native keyboard/NVDA optional STT journey with a declared response fixture.

The real gateway, vault, ledger, retained-input service and UI execute. Only the
transport response is controlled; real owned TLS has its separate seven-case
gate. No public provider, recognition engine or additional socket is contacted.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import ctypes
import importlib.util
import io
import json
import os
from pathlib import Path
from time import monotonic
from unittest.mock import patch
from uuid import uuid4
import wave


def sibling(name):
    path = Path(__file__).with_name(name)
    spec = importlib.util.spec_from_file_location('res14_stt_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextmanager
def owned_profile(store, profile, secret, section, observer):
    """Retire only this helper's synthetic account, even after setup fails."""
    from carr_library.providers import ProviderError, WindowsCredentialVault
    saved = store.save(profile, secret=secret)
    try:
        yield saved
    finally:
        store.remove(saved.id)
        removed = all(row.id != saved.id for row in store.profiles())
        observer.require(removed and not store.warning,
                         'The owned STT profile or its vault cleanup did not complete.')
        vault = store.vault or WindowsCredentialVault()
        try:
            vault.get(saved.credential_ref, saved.credential_binding)
        except ProviderError:
            observer.require(ctypes.get_last_error() == 1168,
                             'Owned STT credential absence was not verified by Windows.')
        else:
            raise AssertionError('The owned STT credential remained after cleanup.')
        section.update(owned_profile_removed=True, owned_credential_removed=True)


def run_stt_journey(context):
    wx, o = context.wx, context.o
    frame, library, state, report = context.frame, context.library, context.state, context.report
    o.require(frame.library is library, 'The STT helper must use the live selected library.')
    from carr_library import provider_stt as wire
    from carr_library.providers import BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile
    from carr_library.remote_transcription import RemoteTranscriptionService
    from carr_library.ui import remote_transcription_dialog as ui
    from carr_library.ui.studio_dialog_language import dialog_translator
    t = dialog_translator(frame, ui._UK)
    recovery = sibling('native_application_recovery_smoke.py')
    foreground = recovery.Foreground()
    identity = uuid4().hex
    work = library.root.parent / ('owned-native-stt-' + identity)
    work.mkdir(parents=False, exist_ok=False)
    exports = work / 'exports'
    exports.mkdir()
    source = work / 'owned-native-stt.wav'
    stream = io.BytesIO()
    with wave.open(stream, 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b'\0\0' * 1600)
    source.write_bytes(stream.getvalue())
    recording = source.read_bytes()
    key = 'native-stt-synthetic-' + uuid4().hex
    store = ProfileStore(library.root / 'api-connections.json')
    section = report.setdefault('optional_stt_journey', {})
    section.update(status='IN_PROGRESS', helper_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    actions_before = len(o.actions)
    seed = ProviderProfile(identity, 'Native STT ' + identity[:8], wire.PROVIDER,
                           wire.ENDPOINT, wire.MODEL, ('stt',))
    with owned_profile(store, seed, key, section, o) as profile:
        request = wire.SpeechToTextRequest(recording, '.wav', 'en')
        expected_body, expected_content_type = wire.multipart(request)
        text = 'Native controlled transcript preserved.'
        reply = wire.canonical({'language_code': 'en', 'language_probability': 0.9, 'text': text,
            'words': [{'type': 'word', 'text': 'Native', 'start': 0, 'end': .025},
                      {'type': 'word', 'text': 'controlled', 'start': .025, 'end': .05},
                      {'type': 'word', 'text': 'transcript', 'start': .05, 'end': .075},
                      {'type': 'word', 'text': 'preserved.', 'start': .075, 'end': .1}],
            'audio_duration_secs': .1})
        calls = []

        class ControlledTransport:
            def post(self, selected, route, payload, headers, **options):
                o.require(selected == profile and route == wire.ROUTE, 'STT fixture received an unexpected account or route.')
                o.require(payload == expected_body, 'STT fixture received data outside the exact selected recording.')
                o.require(headers.get('xi-api-key') == key and headers.get('Content-Type') == expected_content_type,
                          'STT fixture did not receive the admitted vault key and multipart framing.')
                o.require(not options['cancelled'](), 'The controlled STT request was already stopped.')
                calls.append({'route': route, 'request_sha256': request.fingerprint(profile),
                              'payload_sha256': sha256(payload).hexdigest(),
                              'audio_sha256': sha256(recording).hexdigest()})
                return reply

            def get(self, *args, **kwargs):
                raise AssertionError('The STT journey must not discover or fetch any remote content.')

        gateway = ProviderGateway(BudgetLedger(library.root / 'api-operations.sqlite'), transport=ControlledTransport())
        service = RemoteTranscriptionService(library.root, profiles=store, gateway=gateway)
        before_jobs = {row['id'] for row in service.jobs()}
        created_job = None
        section.update(status='IN_PROGRESS', helper_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
            transport='controlled synthetic response injected through the service constructor seam',
            real_gateway=True, real_windows_credential_vault=True, persistent_ledger=True,
            real_tls='separate tests/loopback/test_remote_transcription_wire.py gate',
            external_provider='NOT_RUN', speech_recognition_quality='NOT_RUN',
            audio='authored 100ms silent WAV', audio_sha256=sha256(recording).hexdigest(),
            audio_bytes=len(recording), expected_reply_sha256=sha256(reply).hexdigest())

        def factory(root, **kwargs):
            o.require(Path(root).absolute() == library.root.absolute() and not kwargs,
                      'The STT constructor fixture was requested for another root or operation.')
            return service

        def current_dialog():
            return o.modal(t('Optional remote speech transcription'))

        def control(view, label):
            return o.named(view, t(label))

        def read_aloud(target, expected, label, parts):
            yield from o.tab_to(target)
            o.check('STT exact native text: ' + label, target.GetValue() == expected)
            o.mark(label)
            reader = o.research.NativeReadAll(wx, o.simulator, o.native.GetForegroundWindow,
                                             o.actions, target, expected)
            state['reader'] = reader
            try:
                yield from o.wait(lambda: reader() and o.spoken(label, parts), 'STT actual NVDA speech: ' + label)
                report.setdefault('speech_assertions', []).append({'name': label,
                    'required_text': parts, 'events': o.speech_rows(label)})
            finally:
                state.pop('reader', None)
                reader.close(suppress_errors=state.get('failed', False))

        def choose(title, index):
            yield from o.wait(lambda: o.modal(title), 'STT actual choice: ' + title)
            view = o.modal(title)
            choices = [child for child in o.children(view) if isinstance(child, wx.ListBox)]
            o.require(len(choices) == 1 and 0 <= index < choices[0].GetCount(), 'STT choice is unavailable.')
            yield from o.tab_to(choices[0])
            o.press(wx.WXK_HOME)
            yield from o.tick('STT choice Home')
            for selected in range(index):
                o.press(wx.WXK_DOWN)
                yield from o.tick('STT choice Down')
            o.check('STT exact native choice: ' + title, choices[0].GetSelection() == index)
            o.press(wx.WXK_RETURN)
            yield from o.wait(lambda: not o.shown(view), 'STT choice accepted')

        def open_task():
            yield from o.open_connections()
            view = state['dialog']
            selected = next(i for i, row in enumerate(view.rows) if row.id == profile.id)
            accounts = o.named(view, 'Saved provider accounts')
            yield from o.tab_to(accounts)
            o.press(wx.WXK_HOME)
            yield from o.tick('STT account Home')
            for index in range(selected):
                o.press(wx.WXK_DOWN)
                yield from o.tick('STT account Down')
            o.check('STT exact saved account selected by keyboard', view.selected().id == profile.id)
            yield from o.button(view, 'Run a re&viewed task')
            yield from choose('Task', 0)
            yield from o.wait(lambda: o.modal('Mode override for this task only') or current_dialog(),
                             'STT explicit mode review or already reviewed task mode')
            if o.modal('Mode override for this task only'):
                yield from choose('Mode override for this task only', 1)
            yield from o.wait(current_dialog, 'Ordinary API action opens the dedicated STT workspace')
            view = current_dialog()
            yield from o.wait(lambda: not frame.working, 'STT saved-job inventory worker settled')
            o.check('STT selected profile survives real API handoff',
                    control(view, 'Saved transcription account').GetStringSelection() == profile.name)
            return view

        def edit(view, label, value):
            target = control(view, label)
            yield from o.tab_to(target)
            o.press(ord('A'), wx.MOD_CONTROL)
            o.type_ascii(value)
            yield from o.wait(lambda: target.GetValue() == value, 'STT exact native field: ' + label)
            o.check('STT keyboard field: ' + label, target.GetValue() == value)

        def activate_send(view, label):
            from carr_library.ui.studio_dialog_language import accessible_caption
            caption = accessible_caption(t('&Send reviewed recording...'))
            matches = [child for child in o.children(view) if isinstance(child, wx.Button)
                       and child.GetName() == caption]
            o.require(len(matches) == 1, 'The STT Send action is not uniquely named.')
            yield from o.tab_to(matches[0])
            o.review_mark(label)
            o.press(wx.WXK_RETURN)
            yield from o.tick('STT native Send opens exact reviewed confirmation')

        def confirm(*, accept, label):
            title = t('Send this recording to ElevenLabs?')
            yield from o.wait(lambda: foreground.title(title), 'STT actual native data/cost confirmation')
            hwnd = foreground.title(title)
            o.require(hwnd == o.guard_foreground(), 'STT consent lost its actual foreground owner.')
            rows = []
            for row in foreground.children(hwnd):
                rows.append({'hwnd': row['hwnd'], 'caption': row['text'], 'class': row['class_name'],
                    'id': row['control_id'], 'owned': o.support.window_pid(o.native, row['hwnd']) == os.getpid()
                        and o.native.GetAncestor(row['hwnd'], 2) == hwnd,
                    'visible': row['visible'], 'enabled': row['enabled']})
            no = o.consent_button(rows, affirmative=False)
            o.check('STT actual default-No focus: ' + label, foreground.focus() == no)
            disclosure = {}
            parts = [wire.ENDPOINT, wire.MODEL, '0.0001', 'USD']
            yield from o.wait(lambda: foreground.title(title) == hwnd
                and o.review_disclosure(label, title, parts, disclosure),
                'STT actual owned NVDA exact data/cost disclosure')
            report.setdefault('speech_assertions', []).append({'name': label,
                'required_text': [title, *parts], 'events': disclosure['events']})
            wanted = o.consent_button(rows, affirmative=accept)
            for index in range(8):
                if foreground.focus() == wanted:
                    break
                o.press(wx.WXK_TAB)
                yield from o.tick('STT consent native Tab')
            o.check('STT explicit native consent decision: ' + label, foreground.focus() == wanted)
            section.setdefault('consents', []).append({'accepted': accept, 'window_handle': hwnd,
                'focused_button': wanted, 'speech': disclosure['events'],
                'disclosure': disclosure['observation']})
            o.press(wx.WXK_RETURN)
            yield from o.wait(lambda: not foreground.title(title), 'STT native consent closed')

        def folder(title, destination):
            yield from o.wait(lambda: foreground.title(title), 'STT ordinary export folder picker')
            hwnd = foreground.title(title)
            deadline = monotonic() + 15
            observed = yield from recovery.native_folder_address(o.simulator, foreground, hwnd=hwnd,
                title=title, destination=destination, alt_key=wx.WXK_ALT, control_key=wx.WXK_CONTROL,
                enter_key=wx.WXK_RETURN, type_text=o.type_ascii, actions=o.actions, wait=o.wait)
            targets = [{'hwnd': row['hwnd']} for row in foreground.children(hwnd)
                       if row['class_name'] == 'ToolbarWindow32' and row['visible']]
            o.require(targets and len(targets) <= 16, 'The STT export folder has no bounded native address controls.')
            remaining = deadline - monotonic()
            o.require(remaining > 0, 'STT folder navigation exceeded its unchanged fifteen-second bound.')
            observer = sibling('probe_literature_matrix_providers.py')
            values = observer.observe(wx.GetApp(), targets, min(10, remaining))
            o.require(foreground.title(title) == hwnd, 'The observed STT export picker changed.')
            observed['shell_address'] = recovery.selected_folder_address(values, str(destination))
            observed['provider_observations'] = values
            section['export_folder'] = observed
            for index in range(60):
                buttons = [row for row in foreground.children(hwnd) if row['class_name'] == 'Button'
                    and row['visible'] and row['enabled']
                    and row['text'].replace('&', '') in ('Select Folder', 'OK', 'Open')]
                o.require(len(buttons) == 1, 'The actual STT export folder confirmation is ambiguous.')
                if foreground.focus() == buttons[0]['hwnd']:
                    break
                o.press(wx.WXK_TAB)
                yield from o.tick('STT export folder confirmation Tab')
            o.check('STT actual export folder decision', foreground.focus() == buttons[0]['hwnd'])
            o.press(wx.WXK_RETURN)
            yield from o.wait(lambda: not foreground.title(title), 'STT native export folder accepted')

        with ExitStack() as fixtures:
            fixtures.enter_context(patch.object(ui, 'RemoteTranscriptionService', factory))
            view = yield from open_task()
            yield from o.button(view, t('&Choose recording...'))
            yield from o.file_dialog(t('Choose one local audio or video recording'), source)
            for label, value in (('Input language code, or auto', 'en'), ('Job title', 'Native STT original'),
                    ('Estimated charge, currency units', '0.0001'),
                    ('Maximum local reservation, currency units', '0.00015'), ('Currency code', 'USD')):
                yield from edit(view, label, value)
            yield from o.button(view, t('&Prepare review'))
            yield from o.wait(lambda: not frame.working and control(view, 'Prepared recording and cost review').GetValue(),
                             'STT actual Prepare publishes retained input')
            rows = [row for row in service.jobs() if row['id'] not in before_jobs]
            o.require(len(rows) == 1, 'STT Prepare did not publish exactly one new job.')
            created_job = rows[0]['id']
            reviewed = service.review(created_job)
            o.check('STT native Prepare binds exact source and cost', reviewed.audio_sha256 == sha256(recording).hexdigest()
                and reviewed.audio_bytes == len(recording) and reviewed.request_hash == request.fingerprint(profile)
                and reviewed.estimate_micros == 100 and reviewed.budget_micros == 150)
            o.check('STT native Prepare makes no provider request', not calls and not gateway.ledger.report(created_job))
            yield from read_aloud(control(view, 'Prepared recording and cost review'), ui.review_text(reviewed, t),
                'stt-review', [wire.MODEL, wire.ENDPOINT, 'owned-native-stt.wav', '0.0001', 'USD'])
            yield from activate_send(view, 'stt-decline')
            yield from confirm(accept=False, label='stt-decline')
            o.check('STT native default No preserves unsent job', not calls and not gateway.ledger.report(created_job))
            yield from read_aloud(control(view, 'Remote transcription status'),
                t('Send cancelled. The prepared recording remains available.'), 'stt-unsent',
                [t('Send cancelled. The prepared recording remains available.')])
            yield from activate_send(view, 'stt-accept')
            yield from confirm(accept=True, label='stt-accept')
            yield from o.wait(lambda: not frame.working and control(view, 'Verified transcript text').GetValue() == text,
                             'STT controlled response accepted by real service')
            completed = service.completed(created_job)
            o.check('STT native result has one real gateway settlement', len(calls) == 1
                and gateway.ledger.report(created_job)[0]['state'] == 'complete')
            yield from read_aloud(control(view, 'Verified transcript text'), text, 'stt-completed', [text])
            yield from o.button(view, t('C&lose'))
            yield from o.wait(lambda: not o.shown(view), 'STT first native dialog retired')
            view = yield from open_task()
            saved = control(view, 'Saved remote transcription jobs')
            choices = [index for index in range(saved.GetCount()) if created_job[:8] in saved.GetString(index)]
            o.require(len(choices) == 1, 'The reopened STT job is not uniquely selectable.')
            yield from o.tab_to(saved)
            o.press(wx.WXK_HOME)
            yield from o.tick('STT retained job Home')
            for index in range(choices[0]):
                o.press(wx.WXK_DOWN)
                yield from o.tick('STT retained job Down')
            yield from o.button(view, t('Re&view selected job'))
            yield from o.wait(lambda: not frame.working and control(view, 'Verified transcript text').GetValue() == text,
                             'STT native reopen verifies the same completed response')
            o.check('STT reopen is byte-bound and passive', service.completed(created_job)['receipt'] == completed['receipt'] and len(calls) == 1)
            yield from o.button(view, t('E&xport verified result...'))
            yield from folder(t('Choose a parent folder for a new transcript export'), exports)
            destination = exports / ('remote-transcript-' + created_job)
            yield from o.wait(lambda: not frame.working and destination.is_dir(), 'STT ordinary native export completed')
            expected = {path.name: sha256(path.read_bytes()).hexdigest() for path in Path(completed['result_root']).iterdir()}
            actual = {path.name: sha256(path.read_bytes()).hexdigest() for path in destination.iterdir()}
            o.check('STT native export has exact result bytes without resend', actual == expected and len(calls) == 1)
            yield from read_aloud(control(view, 'Remote transcription status'),
                t('Verified result exported to {path}.', path=destination), 'stt-exported', [str(destination)])
            yield from o.button(view, t('C&lose'))
            yield from o.wait(lambda: not o.shown(view) and not frame.working, 'STT reopened native dialog retired idle')
            o.check('STT authored source is unchanged after export', source.read_bytes() == recording)
            o.require(len(o.actions) > actions_before and len(section.get('consents', [])) == 2,
                      'The STT native journey has no complete keyboard and owned speech evidence.')
            section.update(job_id=created_job, request_sha256=reviewed.request_hash,
                receipt_sha256=completed['receipt']['sha256'], export_sha256=actual,
                gateway_calls=calls, default_no='PASS', reopen_without_send='PASS',
                ordinary_export='PASS', source_unchanged=source.read_bytes() == recording,
                directory_support_sha256=sha256(Path(recovery.__file__).read_bytes()).hexdigest())
    section.update(status='PASS', actual_native_keys=True, owned_nvda=True,
        native_actions_added=len(o.actions) - actions_before)
    return section
