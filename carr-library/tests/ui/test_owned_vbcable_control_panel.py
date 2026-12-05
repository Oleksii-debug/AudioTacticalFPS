"""Read-only diagnostic boundaries; synthetic calls do not qualify Windows/NVDA."""
import base64
import ctypes
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zlib


ROOT = Path(__file__).resolve().parents[2]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


panel = load('owned_panel_contract', 'observe_owned_vbcable_control_panel.py')
capture = load('owned_panel_capture_contract', 'windows_wasapi_capture.py')
SPEAKERS = dict(endpoint_id='owned-speakers', adapter_instance_id='ROOT\\MEDIA\\0000',
                adapter_device_id='owned-adapter', state=1, data_flow='eRender',
                connector_count=1, form_factor=1)
LINE = dict(SPEAKERS, endpoint_id='owned-line', form_factor=2)


class OwnedProcess:
    def __init__(self):
        self.pid = 4321
        self.returncode = None
        self.wait = Mock(side_effect=self.finish)

    def poll(self):
        return self.returncode

    def finish(self, timeout):
        self.returncode = 0
        return 0


class PassiveNative:
    def __init__(self, endpoint):
        self.endpoint_id = endpoint
        self.thread = None
        self.initialized = False
        self.operations = []
        self.close = Mock()
        self.render_levels = Mock(return_value=dict(endpoint_id=endpoint, sessions=[]))

    def _owned(self, pointer, operation):
        self.operations.append(operation)
        return pointer

    def _interface(self, pointer, slot, types, args, operation):
        self.operations.append(operation)
        return ctypes.c_void_p(1)

    def snapshot(self):
        return dict(endpoint_id=self.endpoint_id, state=1, flow=0)


class PanelTests(unittest.TestCase):
    def setup_observation(self):
        process = OwnedProcess()
        owner = SimpleNamespace(start_owned_process=Mock(return_value=process),
                                stop_owned_process=Mock(return_value=True))
        native = SimpleNamespace(processes=Mock(return_value=[]), windows=Mock(return_value=[42]),
            text=Mock(return_value=panel.WINDOW_CLASS), snapshot=Mock(return_value={'loopback': {'checked': False}}),
            close=Mock())
        endpoints = SimpleNamespace(observe_endpoints=Mock(return_value=[dict(SPEAKERS), dict(LINE)]))
        levels = Mock(side_effect=lambda row: dict(endpoint_id=row['endpoint_id'], sessions=[]))
        return process, owner, native, endpoints, levels

    def invoke(self, fixtures, evidence):
        _, owner, native, endpoints, levels = fixtures
        with patch.object(panel.time, 'sleep'):
            panel.observe(Path('/owned/package/VBCABLE_ControlPanel.exe'), SPEAKERS,
                Path('/new/panel.png'), native=native, owner=owner, endpoints=endpoints,
                levels=levels, evidence=evidence)

    def test_exact_owned_panel_and_both_endpoints_are_read_then_closed(self):
        fixtures = self.setup_observation()
        process, owner, native, _, levels = fixtures
        evidence = {}
        self.invoke(fixtures, evidence)
        self.assertEqual([call.args[0]['endpoint_id'] for call in levels.call_args_list],
                         ['owned-line', 'owned-speakers', 'owned-line', 'owned-speakers'])
        self.assertFalse(evidence['panel']['loopback']['checked'])
        self.assertEqual(evidence['ordinary_close'], 'WM_CLOSE')
        self.assertEqual(evidence['owned_family'], 'SETTLED')
        native.close.assert_called_once_with(42, 4321)
        owner.stop_owned_process.assert_called_once_with(process)
        self.assertEqual(owner.start_owned_process.call_args.args[0],
                         [str(Path('/owned/package/VBCABLE_ControlPanel.exe'))])
        self.assertEqual(owner.start_owned_process.call_args.kwargs['stdout'], panel.subprocess.DEVNULL)

    def test_nvda_or_foreign_panel_refused_before_any_panel_or_session_access(self):
        for name in ('nvda.exe', 'nvda_noUIAccess.exe', 'nvda_slave.exe', 'VBCABLE_ControlPanel.exe'):
            with self.subTest(name=name):
                fixtures = self.setup_observation()
                _, owner, native, endpoints, levels = fixtures
                native.processes.return_value = [dict(pid=99, name=name)]
                with self.assertRaises(RuntimeError):
                    self.invoke(fixtures, {})
                owner.start_owned_process.assert_not_called()
                levels.assert_not_called()
                endpoints.observe_endpoints.assert_not_called()

    def test_nvda_arriving_after_launch_still_closes_only_the_owned_panel(self):
        fixtures = self.setup_observation()
        process, owner, native, _, _ = fixtures
        native.processes.side_effect = [[], [], [dict(pid=99, name='nvda.exe')]]
        with self.assertRaisesRegex(RuntimeError, 'all NVDA processes are absent'):
            self.invoke(fixtures, {})
        native.snapshot.assert_not_called()
        native.close.assert_called_once_with(42, process.pid)
        owner.stop_owned_process.assert_called_once_with(process)

    def test_changed_two_endpoint_topology_fails_without_losing_owned_cleanup(self):
        fixtures = self.setup_observation()
        process, owner, native, endpoints, _ = fixtures
        endpoints.observe_endpoints.side_effect = [[dict(SPEAKERS), dict(LINE)],
            [dict(SPEAKERS), dict(LINE, endpoint_id='changed-line')]]
        with self.assertRaisesRegex(RuntimeError, 'topology changed'):
            self.invoke(fixtures, {})
        native.close.assert_called_once_with(42, process.pid)
        owner.stop_owned_process.assert_called_once_with(process)

    def test_primary_snapshot_failure_survives_independent_family_cleanup_error(self):
        fixtures = self.setup_observation()
        process, owner, native, _, _ = fixtures
        failure = ValueError('original snapshot failure')
        native.snapshot.side_effect = failure
        native.close.side_effect = RuntimeError('ordinary close failed')
        owner.stop_owned_process.side_effect = RuntimeError('family cleanup failed')
        evidence = {}
        with self.assertRaises(ValueError) as caught:
            self.invoke(fixtures, evidence)
        self.assertIs(caught.exception, failure)
        self.assertEqual(len(failure.__notes__), 2)
        owner.stop_owned_process.assert_called_once_with(process)
        self.assertNotIn('owned_family', evidence)

    def test_ordinary_close_failure_cannot_claim_success_even_after_family_settles(self):
        fixtures = self.setup_observation()
        _, owner, native, _, _ = fixtures
        native.close.side_effect = RuntimeError('close failed')
        evidence = {}
        with self.assertRaisesRegex(RuntimeError, 'close failed'):
            self.invoke(fixtures, evidence)
        owner.stop_owned_process.assert_called_once()
        self.assertEqual(evidence['owned_family'], 'SETTLED')
        self.assertNotIn('ordinary_close', evidence)

    def test_foreign_line_or_duplicate_id_or_untyped_form_factor_is_refused(self):
        invalid = ([dict(SPEAKERS)],
            [dict(SPEAKERS), dict(LINE, adapter_instance_id='foreign')],
            [dict(SPEAKERS), dict(LINE, endpoint_id=SPEAKERS['endpoint_id'])],
            [dict(SPEAKERS, form_factor=True), dict(LINE)],
            [dict(SPEAKERS), dict(LINE, adapter_device_id='foreign')],
            [dict(SPEAKERS), dict(LINE, state=2)])
        for rows in invalid:
            with self.subTest(rows=rows), self.assertRaises(RuntimeError):
                panel.owned_rows(rows, SPEAKERS)

    def test_process_check_never_admits_foreign_panel_pid(self):
        panel.require_quiet([dict(pid=4321, name=panel.PANEL)], allow_panel_pid=4321)
        with self.assertRaisesRegex(RuntimeError, 'foreign VB-CABLE'):
            panel.require_quiet([dict(pid=4322, name=panel.PANEL)], allow_panel_pid=4321)

    def test_native_process_enumeration_error_survives_failed_handle_close(self):
        native = object.__new__(panel.NativePanel)
        native.kernel = SimpleNamespace(CreateToolhelp32Snapshot=Mock(return_value=123),
            Process32FirstW=Mock(return_value=0), Process32NextW=Mock(), CloseHandle=Mock(return_value=0))
        with self.assertRaisesRegex(RuntimeError, 'Cannot read native process inventory') as caught:
            native.processes()
        native.kernel.CloseHandle.assert_called_once_with(123)
        self.assertIn('snapshot cleanup', caught.exception.__notes__[0])

    def native_menu(self, checked):
        native = object.__new__(panel.NativePanel)
        native.require_window, native.message = Mock(), Mock()
        labels = {98: 'Enable Windows Volume Control', 99: 'Enable Loopback Streaming'}
        def copy(menu, ident, target, capacity, flags):
            target.value = labels[ident]
            return len(target.value)
        native.user = SimpleNamespace(GetMenu=Mock(return_value=10), GetSubMenu=Mock(return_value=20),
            GetMenuItemCount=Mock(side_effect=lambda menu: 1 if menu == 10 else 2),
            GetMenuItemID=Mock(side_effect=lambda menu, pos: (98, 99)[pos]),
            GetMenuStringW=Mock(side_effect=copy),
            GetMenuState=Mock(side_effect=lambda menu, ident, flags: 8 if ident == 99 and checked else 0))
        return native

    def test_exact_pinned_versioned_caption_is_required_and_observed_before_refusal(self):
        self.assertEqual(panel.WINDOW_TITLE,
                         'VB-Audio Virtual Cable Control Panel (Version 3.3.2.0)')
        native = object.__new__(panel.NativePanel)
        native.evidence = {}
        native.pid = Mock(return_value=4321)
        native.text = Mock(side_effect=lambda hwnd, class_name=False:
                           panel.WINDOW_CLASS if class_name else panel.WINDOW_TITLE)
        native.require_window(42, 4321)
        self.assertEqual(native.evidence['window_observations'], [dict(hwnd=42,
            expected_pid=4321, pid=4321, class_name=panel.WINDOW_CLASS, title=panel.WINDOW_TITLE)])
        native.require_window(42, 4321)
        self.assertEqual(len(native.evidence['window_observations']), 1)
        for field, value in (('pid', 99), ('class_name', 'ForeignClass'),
                             ('title', 'VB-Audio Virtual Cable Control Panel'),
                             ('title', panel.WINDOW_TITLE + ' foreign'),
                             ('title', 'VB-Audio Virtual Cable Control Panel (Version 3.3.2.1)')):
            with self.subTest(field=field, value=value):
                observed = dict(pid=4321, class_name=panel.WINDOW_CLASS, title=panel.WINDOW_TITLE)
                observed[field] = value
                native.pid.return_value = observed['pid']
                native.text.side_effect = lambda hwnd, class_name=False: observed[
                    'class_name' if class_name else 'title']
                with self.assertRaises(RuntimeError):
                    native.require_window(42, 4321)
                self.assertEqual(native.evidence['window_observations'][-1],
                                 dict(hwnd=42, expected_pid=4321, **observed))

    def test_window_read_failure_and_bounded_latest_identity_are_preserved(self):
        native = object.__new__(panel.NativePanel)
        native.evidence = {}
        native.pid = Mock(return_value=4321)
        failure = OSError('original native title read failure')
        native.text = Mock(side_effect=[panel.WINDOW_CLASS, failure])
        with self.assertRaises(OSError) as caught:
            native.require_window(42, 4321)
        self.assertIs(caught.exception, failure)
        self.assertEqual(native.evidence['window_observations'][0], dict(hwnd=42,
            expected_pid=4321, pid=4321, class_name=panel.WINDOW_CLASS, read_error=str(failure)))
        for number in range(40):
            native.record_window(dict(hwnd=number, expected_pid=4321, pid=4321,
                                      class_name=panel.WINDOW_CLASS, title=panel.WINDOW_TITLE))
        self.assertEqual(len(native.evidence['window_observations']), 32)
        self.assertTrue(native.evidence['window_observations_truncated'])
        self.assertEqual(native.evidence['window_observations'][-1]['hwnd'], 39)

    def test_actual_menu_check_flag_is_read_without_any_command_or_toggle(self):
        for checked in (False, True):
            native = self.native_menu(checked)
            rows = native.menu(42, 4321)
            self.assertIs(rows[1]['checked'], checked)
            self.assertEqual([call.args for call in native.message.call_args_list],
                             [(42, 0x116, 10), (42, 0x117, 20, 0)])
            self.assertTrue(all(call.args[1] != 0x111 for call in native.message.call_args_list))

    def test_missing_native_menu_state_is_not_treated_as_checked(self):
        native = self.native_menu(False)
        native.user.GetMenuState.return_value = 0xFFFFFFFF
        native.user.GetMenuState.side_effect = None
        with self.assertRaisesRegex(RuntimeError, 'Cannot read'):
            native.menu(42, 4321)

    def test_native_message_allowlist_refuses_wm_command_before_windows_access(self):
        native = object.__new__(panel.NativePanel)
        native.user = SimpleNamespace(SendMessageTimeoutW=Mock())
        with self.assertRaisesRegex(RuntimeError, 'read-only menu'):
            native.message(42, 0x111, 99)
        native.user.SendMessageTimeoutW.assert_not_called()

    def preparation_fixtures(self, *, checked=False, disabled=False):
        fixtures = self.setup_observation()
        native = fixtures[2]
        before = [dict(id=98, text='Enable Windows Volume Control', checked=False,
                       disabled=False, native_flags=0),
                  dict(id=99, text='Enable Loopback Streaming', checked=checked,
                       disabled=disabled, native_flags=(8 if checked else 0) | (3 if disabled else 0))]
        after = [dict(row) for row in before]
        after[1].update(checked=True, native_flags=before[1]['native_flags'] | 8)
        native.snapshot.side_effect = [dict(menu=before, loopback=before[1]),
                                       dict(menu=after, loopback=after[1])]
        native.menu = Mock(return_value=after)
        native.enable_loopback = Mock()
        return fixtures, before, after

    def invoke_preparation(self, fixtures, evidence):
        _, owner, native, endpoints, levels = fixtures
        with patch.object(panel.time, 'sleep'):
            panel.observe(Path('/owned/package/VBCABLE_ControlPanel.exe'), SPEAKERS,
                Path('/new/panel.png'), native=native, owner=owner, endpoints=endpoints,
                levels=levels, evidence=evidence, enable_loopback=True)

    def test_explicit_owned_loopback_preparation_preserves_before_and_only_enables_once(self):
        fixtures, before, after = self.preparation_fixtures()
        process, owner, native, _, _ = fixtures
        evidence = {}
        self.invoke_preparation(fixtures, evidence)
        self.assertEqual(evidence['panel']['menu'], before)
        self.assertEqual(evidence['panel_after_loopback']['menu'], after)
        self.assertEqual([call.args[2] for call in native.snapshot.call_args_list],
                         [Path('/new/panel.png'), Path('/new/panel.prepared.png')])
        native.enable_loopback.assert_called_once_with(42, process.pid, before)
        self.assertTrue(evidence['settings_changed'])
        self.assertEqual(evidence['loopback_preparation']['status'], 'PREPARED')
        self.assertTrue(evidence['loopback_preparation']['command_attempted'])
        native.close.assert_called_once_with(42, process.pid)
        owner.stop_owned_process.assert_called_once_with(process)

    def test_already_enabled_owned_loopback_never_sends_a_command(self):
        fixtures, before, _ = self.preparation_fixtures(checked=True)
        evidence = {}
        self.invoke_preparation(fixtures, evidence)
        native = fixtures[2]
        native.enable_loopback.assert_not_called()
        self.assertEqual(native.snapshot.call_count, 1)
        self.assertFalse(evidence['settings_changed'])
        self.assertFalse(evidence['loopback_preparation']['command_attempted'])
        self.assertEqual(evidence['loopback_preparation']['before'], before[1])
        self.assertEqual(evidence['loopback_preparation']['status'], 'PREPARED')

    def test_disabled_or_malformed_owned_loopback_refuses_before_mutation_and_closes(self):
        for mutation in ('disabled', 'untyped', 'duplicate', 'wrong-label'):
            with self.subTest(mutation=mutation):
                fixtures, before, _ = self.preparation_fixtures(disabled=mutation == 'disabled')
                if mutation == 'untyped':
                    before[1]['checked'] = 0
                elif mutation == 'duplicate':
                    before.append(dict(before[1]))
                elif mutation == 'wrong-label':
                    before[1]['text'] = 'Other command'
                with self.assertRaises(RuntimeError):
                    self.invoke_preparation(fixtures, {})
                fixtures[2].enable_loopback.assert_not_called()
                fixtures[2].close.assert_called_once_with(42, fixtures[0].pid)
                fixtures[1].stop_owned_process.assert_called_once_with(fixtures[0])

    def test_new_nvda_or_changed_topology_refuses_owned_loopback_before_command(self):
        for changed in ('nvda', 'topology'):
            with self.subTest(changed=changed):
                fixtures, _, _ = self.preparation_fixtures()
                if changed == 'nvda':
                    fixtures[2].processes.side_effect = [[], [], [], [dict(pid=99, name='nvda.exe')]]
                else:
                    fixtures[3].observe_endpoints.side_effect = [[dict(SPEAKERS), dict(LINE)],
                        [dict(SPEAKERS), dict(LINE, endpoint_id='foreign-replacement')]]
                with self.assertRaises(RuntimeError):
                    self.invoke_preparation(fixtures, {})
                fixtures[2].enable_loopback.assert_not_called()
                fixtures[1].stop_owned_process.assert_called_once_with(fixtures[0])

    def test_failed_or_unconfirmed_owned_command_never_claims_unchanged_settings(self):
        for failure in ('send', 'unchanged', 'another-menu', 'cleanup', 'topology'):
            with self.subTest(failure=failure):
                fixtures, before, after = self.preparation_fixtures()
                native, endpoints = fixtures[2:4]
                if failure == 'send':
                    native.enable_loopback.side_effect = RuntimeError('native send failure')
                elif failure == 'unchanged':
                    native.menu.return_value = before
                elif failure == 'another-menu':
                    after[0].update(checked=True, native_flags=8)
                elif failure == 'cleanup':
                    native.close.side_effect = RuntimeError('owned close failure')
                else:
                    endpoints.observe_endpoints.side_effect = [[dict(SPEAKERS), dict(LINE)],
                        [dict(SPEAKERS), dict(LINE)],
                        [dict(SPEAKERS), dict(LINE, endpoint_id='changed-after-command')]]
                evidence = {}
                with patch.object(panel.time, 'monotonic', side_effect=[0, 0, 3]), \
                     self.assertRaises(RuntimeError):
                    self.invoke_preparation(fixtures, evidence)
                self.assertIsNot(evidence['settings_changed'], False)
                self.assertEqual(evidence['loopback_preparation']['status'], 'NOT_COMPLETED')
                self.assertTrue(evidence['loopback_preparation']['command_attempted'])
                fixtures[1].stop_owned_process.assert_called_once_with(fixtures[0])

    def test_native_preparation_sends_only_exact_owned_menu_command_and_rechecks_state(self):
        native = self.native_menu(False)
        before = native.menu(42, 4321)
        native.user.SendMessageTimeoutW = Mock(return_value=1)
        native.enable_loopback(42, 4321, before)
        sent = native.user.SendMessageTimeoutW.call_args.args
        self.assertEqual(sent[:6], (42, 0x111, 99, 0, 0x23, 1000))
        self.assertGreaterEqual(native.require_window.call_count, 4)
        native.user.SendMessageTimeoutW.reset_mock()
        native.require_window.side_effect = RuntimeError('foreign owned-window identity')
        with self.assertRaisesRegex(RuntimeError, 'foreign owned-window'):
            native.enable_loopback(42, 4321, before)
        native.user.SendMessageTimeoutW.assert_not_called()

    def test_default_observer_stays_read_only_even_when_loopback_is_unchecked(self):
        fixtures, _, _ = self.preparation_fixtures()
        evidence = {}
        self.invoke(fixtures, evidence)
        fixtures[2].enable_loopback.assert_not_called()
        self.assertEqual(fixtures[2].snapshot.call_count, 1)
        self.assertNotIn('loopback_preparation', evidence)

    def test_preparation_flag_after_nvda_refuses_before_source_or_native_access(self):
        with patch.object(panel, 'admit_source') as admission, \
             self.assertRaisesRegex(RuntimeError, 'only before NVDA'):
            panel.main(['--source-commit', 'a' * 40, '--audio-receipt', 'audio.json',
                        '--render-receipt', 'render.json', '--phase', 'after-nvda',
                        '--output', 'panel.json', '--enable-owned-loopback'])
        admission.assert_not_called()

    def passive_fixture(self):
        native = PassiveNative(SPEAKERS['endpoint_id'])
        def create(clsid, outer, context, iid, pointer):
            pointer._obj.value = 123
            return 0
        ole = SimpleNamespace(CoInitializeEx=Mock(return_value=0), CoUninitialize=Mock(),
            CoTaskMemFree=Mock(), CoCreateInstance=Mock(side_effect=create))
        backend = SimpleNamespace(_NativeWasapi=Mock(return_value=native), GUID=capture.GUID,
                                  _guid=capture._guid, _same_endpoint=capture._same_endpoint)
        return native, ole, backend

    def test_passive_endpoint_path_never_initializes_or_starts_an_audio_client(self):
        native, ole, backend = self.passive_fixture()
        with patch.object(panel.ctypes, 'WinDLL', return_value=ole, create=True):
            result = panel.passive_levels(SPEAKERS, backend)
        self.assertEqual(result['endpoint_id'], SPEAKERS['endpoint_id'])
        self.assertEqual(native.operations, ['MMDeviceEnumerator', 'IMMDeviceEnumerator.GetDevice',
                                             'IMMDevice.QueryInterface(IMMEndpoint)'])
        self.assertTrue(native.initialized)
        native.close.assert_called_once()
        native.render_levels.assert_called_once()

    def test_passive_gain_failure_retains_original_error_and_closes_com(self):
        native, ole, backend = self.passive_fixture()
        failure = ValueError('native read failed')
        native.render_levels.side_effect = failure
        native.close.side_effect = RuntimeError('cleanup failed')
        with patch.object(panel.ctypes, 'WinDLL', return_value=ole, create=True), \
             self.assertRaises(ValueError) as caught:
            panel.passive_levels(SPEAKERS, backend)
        self.assertIs(caught.exception, failure)
        native.close.assert_called_once()
        self.assertIn('cleanup failed', failure.__notes__[0])

    def test_wrong_signature_or_publisher_is_rejected_despite_exact_file_pin(self):
        valid = dict(status='Valid', signature_type='Authenticode', thumbprint=panel.SIGNER,
                     subject='CN=BUREL VINCENT Entrepreneur individuel, O=Vendor', timestamp_thumbprint='actual')
        for change in ({'status': 'NotTrusted'}, {'signature_type': 'Catalog'},
                       {'thumbprint': 'foreign'}, {'subject': 'CN=other'}):
            outcome = SimpleNamespace(stdout=json.dumps({**valid, **change}).encode(), stderr=b'', returncode=0)
            with self.subTest(change=change), patch.dict(panel.os.environ, {'SystemRoot': 'C:/Windows'}), \
                 patch.object(panel.subprocess, 'run', return_value=outcome), \
                 self.assertRaisesRegex(RuntimeError, 'Windows did not trust'):
                panel.verify_signature(Path('/pinned/panel.exe'))
        with patch.dict(panel.os.environ, {'SystemRoot': 'C:/Windows'}), \
             patch.object(panel.subprocess, 'run', return_value=SimpleNamespace(stdout=json.dumps(valid).encode(), stderr=b'', returncode=0)):
            self.assertEqual(panel.verify_signature(Path('/pinned/panel.exe')), valid)

    def test_signature_host_receives_literal_unicode_path_and_its_own_modules(self):
        path = Path('/owned/[literal] Українська panel.exe')
        valid = dict(status='Valid', signature_type='Authenticode', thumbprint=panel.SIGNER,
                     subject='CN=BUREL VINCENT Entrepreneur individuel, O=Vendor', timestamp_thumbprint='actual')
        outcome = SimpleNamespace(stdout=json.dumps(valid).encode(), stderr=b'', returncode=0)
        evidence = {}
        inherited = {'SystemRoot': 'C:/Windows', 'PSMODULEPATH': 'foreign-host-upper',
                     'PSModulePath': 'foreign-host-mixed'}
        with patch.object(panel.os, 'environ', inherited), \
             patch.object(panel.subprocess, 'run', return_value=outcome) as execute:
            self.assertEqual(panel.verify_signature(path, evidence=evidence), valid)
            self.assertEqual(panel.os.environ['PSMODULEPATH'], 'foreign-host-upper')
            # Windows environment names are case-insensitive; do not retain
            # duplicate inherited spellings in the child environment block.
            environment = execute.call_args.kwargs['env']
            self.assertEqual([key for key in environment if key.casefold() == 'psmodulepath'],
                             ['PSMODULEPATH'])
        argv = execute.call_args.args[0]
        self.assertEqual(argv[-2], '-EncodedCommand')
        command = base64.b64decode(argv[-1], validate=True).decode('utf-16-le')
        self.assertIn('\n$s = Get-AuthenticodeSignature -LiteralPath $env:CARR_PANEL_SIGNATURE_PATH\n', command)
        self.assertNotIn(str(path), command)
        self.assertEqual(environment['CARR_PANEL_SIGNATURE_PATH'], str(path))
        self.assertEqual(environment['PSMODULEPATH'], str(Path(argv[0]).parent / 'Modules'))
        self.assertEqual(evidence['signature_probe']['trust_admission'], 'ACCEPTED')
        self.assertEqual(evidence['signature_probe']['stdout']['sha256'], hashlib.sha256(outcome.stdout).hexdigest())
        self.assertEqual(execute.call_args.kwargs['timeout'], 20)

    def test_failed_signature_child_retains_original_streams_and_never_admits_trust(self):
        evidence = {}
        outcome = SimpleNamespace(stdout=b'{"status":"Valid"}\r\n',
            stderr=b'Get-AuthenticodeSignature: original native failure\r\n', returncode=1)
        with patch.dict(panel.os.environ, {'SystemRoot': 'C:/Windows'}), \
             patch.object(panel.subprocess, 'run', return_value=outcome), \
             self.assertRaisesRegex(RuntimeError, 'signature verification failed'):
            panel.verify_signature(Path('/pinned/panel.exe'), evidence=evidence)
        probe = evidence['signature_probe']
        self.assertEqual(probe['returncode'], 1)
        self.assertEqual(probe['trust_admission'], 'REFUSED')
        for field in ('stdout', 'stderr'):
            self.assertEqual(base64.b64decode(probe[field]['base64']), getattr(outcome, field))
            self.assertFalse(probe[field]['truncated'])

    def test_signature_timeout_retains_partial_original_streams_and_primary_error(self):
        evidence = {}
        failure = panel.subprocess.TimeoutExpired(['owned-powershell'], 20,
            output=b'original partial stdout', stderr=b'original partial stderr')
        with patch.dict(panel.os.environ, {'SystemRoot': 'C:/Windows'}), \
             patch.object(panel.subprocess, 'run', side_effect=failure), \
             self.assertRaises(panel.subprocess.TimeoutExpired) as caught:
            panel.verify_signature(Path('/pinned/panel.exe'), evidence=evidence)
        self.assertIs(caught.exception, failure)
        probe = evidence['signature_probe']
        self.assertEqual(probe['process_status'], 'TIMEOUT')
        self.assertEqual(probe['trust_admission'], 'REFUSED')
        self.assertEqual(base64.b64decode(probe['stdout']['base64']), failure.stdout)
        self.assertEqual(base64.b64decode(probe['stderr']['base64']), failure.stderr)

    def test_oversized_signature_output_records_only_bounded_original_prefix_then_refuses(self):
        for stream in ('stdout', 'stderr'):
            with self.subTest(stream=stream):
                outcome = SimpleNamespace(stdout=b'{}', stderr=b'', returncode=0)
                raw = b'x' * 8193
                setattr(outcome, stream, raw)
                evidence = {}
                with patch.dict(panel.os.environ, {'SystemRoot': 'C:/Windows'}), \
                     patch.object(panel.subprocess, 'run', return_value=outcome), \
                     self.assertRaisesRegex(RuntimeError, 'finite bound'):
                    panel.verify_signature(Path('/pinned/panel.exe'), evidence=evidence)
                probe = evidence['signature_probe']
                self.assertEqual(probe['trust_admission'], 'REFUSED')
                self.assertEqual(base64.b64decode(probe[stream]['base64']), raw[:8192])
                self.assertEqual(probe[stream]['bytes'], len(raw))
                self.assertEqual(probe[stream]['sha256'], hashlib.sha256(raw).hexdigest())
                self.assertTrue(probe[stream]['truncated'])

    def test_signature_process_start_error_retains_primary_and_bounded_reason(self):
        evidence = {}
        failure = OSError('original launch failure ' + 'x' * 5000)
        with patch.dict(panel.os.environ, {'SystemRoot': 'C:/Windows'}), \
             patch.object(panel.subprocess, 'run', side_effect=failure), \
             self.assertRaises(OSError) as caught:
            panel.verify_signature(Path('/pinned/panel.exe'), evidence=evidence)
        self.assertIs(caught.exception, failure)
        probe = evidence['signature_probe']
        self.assertEqual(probe['process_status'], 'START_FAILED')
        self.assertEqual(probe['trust_admission'], 'REFUSED')
        self.assertEqual(len(probe['error']), 4096)
        self.assertTrue(probe['error'].startswith('original launch failure'))

    def test_invalid_signature_encoding_still_retains_exact_original_bytes(self):
        evidence = {}
        outcome = SimpleNamespace(stdout=b'\xff', stderr=b'', returncode=0)
        with patch.dict(panel.os.environ, {'SystemRoot': 'C:/Windows'}), \
             patch.object(panel.subprocess, 'run', return_value=outcome), \
             self.assertRaises(UnicodeDecodeError):
            panel.verify_signature(Path('/pinned/panel.exe'), evidence=evidence)
        probe = evidence['signature_probe']
        self.assertEqual(probe['trust_admission'], 'REFUSED')
        self.assertEqual(base64.b64decode(probe['stdout']['base64']), b'\xff')

    def test_held_bytes_refuse_truncation_growth_and_same_length_replacement(self):
        with patch.object(panel, 'PANEL_BYTES', 3), \
             patch.object(panel, 'PANEL_SHA256', hashlib.sha256(b'abc').hexdigest()):
            stream = io.BytesIO(b'abc')
            panel.verify_panel_stream(stream)
            self.assertEqual(stream.tell(), 0)
            for raw in (b'ab', b'abcd', b'abd'):
                with self.subTest(raw=raw), self.assertRaisesRegex(RuntimeError, 'bytes changed'):
                    panel.verify_panel_stream(io.BytesIO(raw))

    def test_native_pixels_keep_exact_rgb_values_and_dimensions(self):
        raw = panel.png_from_bgra(2, 1, bytes((1, 2, 3, 0, 4, 5, 6, 0)))
        self.assertTrue(raw.startswith(b'\x89PNG\r\n\x1a\n'))
        offset, parts = 8, {}
        while offset < len(raw):
            size = struct.unpack_from('>I', raw, offset)[0]
            name, payload = raw[offset + 4:offset + 8], raw[offset + 8:offset + 8 + size]
            self.assertEqual(struct.unpack_from('>I', raw, offset + 8 + size)[0], zlib.crc32(name + payload))
            parts[name] = payload
            offset += size + 12
        self.assertEqual(struct.unpack_from('>II', parts[b'IHDR']), (2, 1))
        self.assertEqual(zlib.decompress(parts[b'IDAT']), bytes((0, 3, 2, 1, 6, 5, 4)))
        with self.assertRaisesRegex(RuntimeError, 'fixed bounds'):
            panel.png_from_bgra(1601, 1, b'')

    def test_every_owned_image_resource_is_released_and_primary_error_survives(self):
        events = []
        def release(name, result):
            events.append(name)
            return result
        primary = ValueError('original pixel failure')
        panel.release_image_resources(primary,
            [('restore', lambda: release('restore', 0))],
            [('bitmap', lambda: release('bitmap', 1))],
            [('memory DC', lambda: release('memory', 0))],
            [('window DC', lambda: release('window', 1))])
        self.assertEqual(events, ['restore', 'bitmap', 'memory', 'window'])
        self.assertEqual(len(primary.__notes__), 2)
        with self.assertRaisesRegex(RuntimeError, 'image cleanup failed'):
            panel.release_image_resources(None, [('bitmap', lambda: 0)])


if __name__ == '__main__':
    unittest.main()
