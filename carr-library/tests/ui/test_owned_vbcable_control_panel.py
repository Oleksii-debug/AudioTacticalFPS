"""Read-only diagnostic boundaries; synthetic calls do not qualify Windows/NVDA."""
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
            outcome = SimpleNamespace(stdout=json.dumps({**valid, **change}), stderr='')
            with self.subTest(change=change), patch.dict(panel.os.environ, {'SystemRoot': 'C:/Windows'}), \
                 patch.object(panel.subprocess, 'run', return_value=outcome), \
                 self.assertRaisesRegex(RuntimeError, 'Windows did not trust'):
                panel.verify_signature(Path('/pinned/panel.exe'))
        with patch.dict(panel.os.environ, {'SystemRoot': 'C:/Windows'}), \
             patch.object(panel.subprocess, 'run', return_value=SimpleNamespace(stdout=json.dumps(valid), stderr='')):
            self.assertEqual(panel.verify_signature(Path('/pinned/panel.exe')), valid)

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
