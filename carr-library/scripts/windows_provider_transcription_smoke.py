"""Native Windows reviewed remote transcription with synthetic provider boundaries.

Actual wx controls, current desktop worker, broker, ledger, PCM parser and
create-only derivative writer execute. No remote API, account, OS vault,
recognition quality, physical capture or manual NVDA qualification is claimed.
"""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
import faulthandler
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import struct
import sys
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from time import monotonic, sleep
import traceback
import wave

MODULES = (
    'carr_library.providers', 'carr_library.provider_speech',
    'carr_library.ui.api_connections', 'carr_library.ui.provider_speech',
    'carr_library.ui.desktop_app', 'carr_library.audio.ffmpeg',
    'carr_library.audio.jobs', 'carr_library.operations.broker',
    'carr_library.research.export_file',
)


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--source', type=Path)
    mode.add_argument('--expect-installed', action='store_true')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows required.'}))
        return 77
    source = args.source.resolve(strict=True) if args.source is not None else None
    if source is not None:
        sys.path.insert(0, str(source / 'src'))
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    import wx
    from carr_library.application import LibraryApp
    from carr_library.operations import ResourceBroker, ResourceRequest
    from carr_library.providers import ProviderProfile
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui import api_connections, provider_speech

    def inventory():
        result = {}
        for name in MODULES:
            path = Path(importlib.import_module(name).__file__).resolve(strict=True)
            if source is not None:
                assert path == source / 'src' / (name.replace('.', '/') + '.py'), name
            else:
                assert 'site-packages' in [part.casefold() for part in path.parts], name
            result[name] = {'path': str(path), 'size': path.stat().st_size,
                            'sha256': sha256(path.read_bytes()).hexdigest()}
        return result
    origins = inventory()
    def offline(*args, **kwargs):
        raise OSError('Network disabled during synthetic native transcription acceptance.')
    socket.create_connection = socket.socket.connect = socket.socket.connect_ex = offline

    gui, checks, errors, metrics = wx.App(False), [], [], {}
    deadline = monotonic() + 180
    faulthandler.dump_traceback_later(180, exit=True)
    frame, temporary, frame_destroyed = None, None, [False]
    old_message, old_picker = wx.MessageBox, wx.FileDialog
    old_controller, old_reserve = api_connections.ConnectionsController, ResourceBroker.reserve
    current_visit = {'name': None, 'cancel': False, 'destroy': False, 'output': None}
    waiting, approvals, requests, worker_threads, vault_reads = Event(), [], [], [], []
    mutation = [None]
    foreground = get_ident()

    def check(label, value):
        if not value:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def pump(predicate, label, seconds=20):
        end = min(deadline, monotonic() + seconds)
        while True:
            gui.Yield()
            if errors:
                raise AssertionError(errors[-1])
            if predicate():
                return
            if monotonic() >= end:
                raise TimeoutError(label)
            sleep(.01)

    def descendants(window):
        for child in window.GetChildren():
            yield child
            yield from descendants(child)

    def named(window, name):
        values = [child for child in descendants(window) if child.GetName() == name]
        assert len(values) == 1, name
        return values[0]

    def press(button):
        assert isinstance(button, wx.Button) and button.IsEnabled()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event)

    def modal(title):
        values = [window for window in wx.GetTopLevelWindows()
                  if isinstance(window, wx.Dialog) and window.GetTitle() == title
                  and window.GetParent() is frame and window.IsModal()]
        assert len(values) == 1, title
        return values[0]

    class Vault:
        def __init__(self):
            self.values = {}
        def put(self, reference, binding, secret):
            self.values[reference, binding] = secret
        def get(self, reference, binding):
            vault_reads.append((reference, binding))
            return self.values[reference, binding]
        def delete(self, reference, binding):
            self.values.pop((reference, binding))

    class Transport:
        def post(self, profile, route, payload, headers, **kwargs):
            worker_threads.append(get_ident())
            assert route == '/speech-to-text' and type(payload) is bytes
            assert profile.model == 'scribe_v2' and profile.capabilities == ('stt',)
            assert original_audio in payload and b'filename="audio.wav"' in payload
            assert headers.get('xi-api-key') == 'synthetic_native_stt_key_0123456789'
            active = broker.snapshot()['leases']
            assert len(active) == 1
            reservation = active[0]['operation_id']
            assert reservation.startswith('provider:')
            with closing(sqlite3.connect((library.root / 'api-operations.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
                saved = db.execute('SELECT id,state FROM operation').fetchall()
            assert saved == [(reservation.split(':', 1)[1], 'reserved')]
            requests.append({'route': route, 'model': profile.model,
                'operation_id': saved[0][0], 'source_sha256': source_digest})
            return json.dumps({'language_code': 'en', 'language_probability': .75,
                'text': 'Synthetic verified derivative.',
                'words': [{'text': 'Synthetic', 'type': 'word', 'start': 0, 'end': .25, 'logprob': -.2},
                          {'text': ' ', 'type': 'spacing', 'start': None, 'end': None},
                          {'text': 'verified derivative.', 'type': 'word', 'start': .25,
                           'end': .9, 'logprob': -.3}],
                'transcription_id': 'synthetic_native_only',
                'audio_duration_secs': 1}).encode('utf-8')

    class SelectedFileDialog(old_picker):
        def __init__(self, parent, message, **kwargs):
            super().__init__(parent, message, **kwargs)
            self.selected_output = 'transcript JSON' in message
        def ShowModal(self):
            return wx.ID_OK
        def GetPath(self):
            return str(current_visit['output'] if self.selected_output else audio_path)

    def approve(text, title, style, parent):
        assert title == 'Approve exact audio and estimated cost' and parent is frame
        assert get_ident() == foreground
        assert source_digest in text and 'scribe_v2' in text and 'Language requested: en' in text
        assert 'USD 0.000001' in text and 'may retain audio and transcripts' in text
        assert style & wx.NO_DEFAULT and style & wx.YES_NO
        approvals.append({'visit': current_visit['name'], 'source_sha256': source_digest})
        if mutation[0] is not None:
            mutation[0]()
        return wx.YES

    @contextmanager
    def observed_reserve(owner, request, **kwargs):
        operation = kwargs.get('operation_id', '')
        if owner.root == library.root / 'runtime' / 'resources' and operation.startswith('provider-stt:'):
            waiting.set()
        with old_reserve(owner, request, **kwargs) as lease:
            yield lease

    def fill():
        try:
            dialog = modal('Review remote speech transcription')
            visit = current_visit['name']
            current_visit['opened'] = True
            names = ('Selected PCM WAV file', 'New transcript JSON output',
                     'Requested transcription language code', 'Approved transcription estimate in USD',
                     'Review selected audio', 'Cancel remote transcription review')
            check(visit + ': actual native controls expose distinct spoken names',
                  all(named(dialog, name).GetName() == name for name in names))
            if current_visit['destroy']:
                dialog.Destroy()
                return
            if current_visit['cancel']:
                press(named(dialog, 'Cancel remote transcription review'))
                return
            press(named(dialog, 'Choose audio file'))
            press(named(dialog, 'Choose transcript json'))
            named(dialog, 'Requested transcription language code').SetValue('en')
            named(dialog, 'Approved transcription estimate in USD').SetValue('0.000001')
            check(visit + ': actual native fields retain the explicitly selected task',
                  named(dialog, 'Selected PCM WAV file').GetValue() == str(audio_path)
                  and named(dialog, 'New transcript JSON output').GetValue() == str(current_visit['output'])
                  and named(dialog, 'Requested transcription language code').GetValue() == 'en')
            press(named(dialog, 'Review selected audio'))
        except BaseException:
            errors.append(traceback.format_exc())
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)

    def start(visit, output, *, cancel=False, destroy=False, settings=False):
        current_visit.update(name=visit, output=output, cancel=cancel, destroy=destroy, opened=False)
        if settings:
            def selected_account():
                try:
                    dialog = modal('AI and API connections')
                    listing = named(dialog, 'Saved provider accounts')
                    assert listing.GetCount() == 1
                    listing.SetSelection(0)
                    buttons = [child for child in descendants(dialog) if isinstance(child, wx.Button)
                               and child.GetLabel().replace('&', '') == 'Run a reviewed task']
                    assert len(buttons) == 1
                    check('existing Settings selector exposes only the explicit STT profile',
                          profile.name in listing.GetString(0))
                    press(buttons[0])
                    wx.CallAfter(fill)
                except BaseException:
                    errors.append(traceback.format_exc())
                    for window in wx.GetTopLevelWindows():
                        if isinstance(window, wx.Dialog) and window.IsModal():
                            window.EndModal(wx.ID_CANCEL)
            wx.CallAfter(selected_account)
            api_connections.show_api_connections(frame)
            # The existing Settings handler queues the reviewed audio form.
            pump(lambda: current_visit['opened'],
                 'Settings dispatch did not return.')
        else:
            wx.CallAfter(fill)
            provider_speech.show_remote_transcription(frame, controller, profile)
        if errors:
            raise AssertionError(errors[-1])

    result = None
    try:
        temporary = TemporaryDirectory(prefix='carr-native-provider-stt-')
        root = Path(temporary.name)
        library = LibraryApp(root / 'library')
        library.create_workspace('Synthetic reviewed speech')
        audio_path = root / 'source.wav'
        with wave.open(str(audio_path), 'wb') as writer:
            writer.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
            writer.writeframes(struct.pack('<h', 1200) * 8000)
        original_audio, source_digest = audio_path.read_bytes(), sha256(audio_path.read_bytes()).hexdigest()
        vault = Vault()
        controller = old_controller(library.root, vault=vault, transport=Transport())
        profile = controller.store.save(ProviderProfile('native-stt', 'Synthetic explicit speech account',
            'elevenlabs', 'https://api.elevenlabs.io/v1', 'scribe_v2', ('stt',)),
            secret='synthetic_native_stt_key_0123456789')
        broker = ResourceBroker.for_app(library.root)
        frame = DesktopFrame(library)
        frame.Show()
        gui.SetTopWindow(frame)
        frame_id = frame.GetId()
        def destroyed(event):
            if event.GetId() == frame_id:
                frame_destroyed[0] = True
            event.Skip()
        frame.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        wx.FileDialog, wx.MessageBox = SelectedFileDialog, approve
        api_connections.ConnectionsController = lambda root: controller if Path(root) == library.root else None
        ResourceBroker.reserve = observed_reserve
        check('opening the native host creates no provider operation or credential read',
              requests == [] and vault_reads == [] and not (library.root / 'api-operations.sqlite').exists())

        start('cancel-review', root / 'cancel.json', cancel=True)
        check('native input Cancel starts no worker, provider request or ledger',
              not frame.working and requests == [] and vault_reads == []
              and not (library.root / 'api-operations.sqlite').exists())

        output = root / 'accepted.json'
        start('approved-review', output, settings=True)
        pump(lambda: not frame.working and frame._remote_transcription_token is None,
             'Actual native reviewed transcription did not settle.')
        saved = json.loads(output.read_text(encoding='utf-8'))
        check('review and paid phases use the existing host worker off the GUI thread',
              worker_threads and all(identity != foreground for identity in worker_threads))
        check('one explicit hash and cost confirmation authorizes one synthetic request',
              len(approvals) == 1 and len(requests) == 1 and len(vault_reads) == 1)
        check('the actual create-only result binds source, model and requested language',
              saved['schema'] == 'carr-provider-transcription/1'
              and saved['source']['sha256'] == source_digest and saved['source']['frames'] == 8000
              and saved['requested_model'] == 'scribe_v2' and saved['requested_language'] == 'en')
        check('bounded provider text and estimated word times remain review data',
              saved['transcript']['text'] == 'Synthetic verified derivative.'
              and saved['transcript']['words'][0]['start'] == 0
              and saved['transcript']['words'][-1]['end'] == .9)
        with closing(sqlite3.connect((library.root / 'api-operations.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
            rows = db.execute('SELECT id,state,output_sha256 FROM operation').fetchall()
        check('live reservation and completed existing ledger use the same operation identity',
              len(rows) == 1 and rows[0][0] == requests[0]['operation_id'] and rows[0][1] == 'complete'
              and rows[0][2] == saved['response_sha256'])
        check('native completion restores host controls and releases admission',
              not frame.busy and frame.choice.IsEnabled() and not frame.cancel_button.IsEnabled()
              and broker.snapshot()['leases'] == [])
        check('successful export leaves no intermediate provider result',
              list(root.glob('.provider-result-*')) == [])

        mutation[0] = lambda: audio_path.write_bytes(original_audio[:-2] + b'\x00\x00')
        start('changed-source', root / 'changed.json')
        pump(lambda: not frame.working and frame._remote_transcription_token is None,
             'Changed audio refusal did not settle.')
        mutation[0] = None
        check('post-review source change is refused before any additional charge',
              len(approvals) == 2 and len(requests) == 1 and len(vault_reads) == 1
              and not (root / 'changed.json').exists())
        audio_path.write_bytes(original_audio)

        waiting.clear()
        with broker.reserve(ResourceRequest(cpu_slots=broker.limits.cpu_slots),
                            operation_id='native-other-task'):
            start('resource-cancel', root / 'resource-cancel.json')
            pump(waiting.is_set, 'The actual review did not reach shared resource admission.')
            press(frame.cancel_button)
            pump(lambda: not frame.working and frame._remote_transcription_token is None,
                 'Native host Cancel did not settle the waiting review.')
            check('native host Cancel revokes queued review without approval or credential access',
                  len(approvals) == 2 and len(requests) == 1 and len(vault_reads) == 1
                  and not (root / 'resource-cancel.json').exists())
            check('cancelled review retains the unrelated live reservation',
                  len(broker.snapshot()['leases']) == 1)
        check('cancelled review leaves no resource lease after the unrelated owner exits',
              broker.snapshot()['leases'] == [])

        start('destroy-form', root / 'destroy-form.json', destroy=True)
        check('direct native form Destroy cannot revive approval or start a worker',
              not frame.working and frame._remote_transcription_token is None
              and len(approvals) == 2 and len(requests) == 1)

        waiting.clear()
        with broker.reserve(ResourceRequest(cpu_slots=broker.limits.cpu_slots),
                            operation_id='native-destroy-barrier'):
            start('destroy-waiting-host', root / 'destroy-host.json')
            pump(waiting.is_set, 'The final native review did not reach shared admission.')
            executor, cancel_event = frame.executor, frame.cancel_event
            frame.Destroy()
            pump(lambda: frame_destroyed[0] and cancel_event.is_set(),
                 'Actual host Destroy did not revoke the waiting request.')
            executor.shutdown(wait=True, cancel_futures=True)
            gui.Yield()
            check('direct native host Destroy cancels and joins its same queued worker',
                  cancel_event.is_set() and len(requests) == 1 and len(approvals) == 2
                  and len(broker.snapshot()['leases']) == 1 and not (root / 'destroy-host.json').exists())
        check('destroyed owner leaves no admitted transcription reservation',
              broker.snapshot()['leases'] == [])
        check('the only successful source and derivative remain exact',
              audio_path.read_bytes() == original_audio
              and json.loads(output.read_text(encoding='utf-8')) == saved)
        check('all native check identities are distinct', len(checks) == len(set(checks)))
        assert len(checks) == len(set(checks)) == 29
        metrics = {'source_sha256': source_digest, 'source_bytes': len(original_audio),
            'source_frames': 8000, 'sample_rate': 8000, 'channels': 1,
            'derivative_sha256': sha256(output.read_bytes()).hexdigest(),
            'synthetic_provider_requests': len(requests), 'explicit_approvals': len(approvals),
            'ledger_operations': len(rows), 'model': 'scribe_v2', 'requested_language': 'en'}
        result = {'schema': 'carr-native-provider-transcription/1', 'status': 'PASS',
            'mode': 'source' if source is not None else 'installed', 'checks': checks,
            'metrics': metrics, 'origins': origins, 'native_controls': 'EXECUTED',
            'actual_current_pcm': 'EXECUTED', 'existing_worker_broker_ledger': 'EXECUTED',
            'provider_transport': 'SYNTHETIC_INJECTED_RESPONSE',
            'native_file_picker': 'CONTROLLED_RESPONSE_NOT_QUALIFIED',
            'human_consent': 'CONTROLLED_RESPONSE_NOT_QUALIFIED', 'actual_remote_api': 'NOT_RUN',
            'actual_credential_vault': 'NOT_RUN', 'speech_accuracy': 'NOT_CLAIMED',
            'microphone_capture': 'NOT_RUN', 'manual_nvda': 'NOT_RUN'}
    except BaseException:
        errors.append(traceback.format_exc())
        result = {'schema': 'carr-native-provider-transcription/1', 'status': 'FAIL',
                  'checks': checks, 'metrics': metrics, 'origins': origins, 'errors': errors}
    finally:
        ResourceBroker.reserve = old_reserve
        api_connections.ConnectionsController = old_controller
        wx.MessageBox, wx.FileDialog = old_message, old_picker
        if frame is not None:
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            if not frame_destroyed[0]:
                frame.Destroy()
            gui.Yield()
        if temporary is not None:
            temporary.cleanup()
        faulthandler.cancel_dump_traceback_later()
    final = inventory()
    if final != origins:
        result['status'] = 'FAIL'
        result.setdefault('errors', []).append('Loaded source bytes changed during the native sequence.')
    result['origins_after'] = final
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True) + '\n'
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open('x', encoding='utf-8', newline='\n') as stream:
            stream.write(encoded)
    print(encoded, flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
