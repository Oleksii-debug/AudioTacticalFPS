"""Synthetic COM-boundary contracts; these never constitute Windows/audio PASS."""
import ctypes as C
import importlib.util
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from unittest.mock import patch
import unittest
SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_audio_session_observer.py'
SPEC = importlib.util.spec_from_file_location('passive_audio_observer_contract_subject', SCRIPT)
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)
ENDPOINT = '{0.0.0.00000000}.{owned-speaker-Україна}'

class Function:

    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)

class FakeAudio:
    """The real observer runs; only native DLL/vtable boundaries are substituted."""

    def __init__(self):
        self.events, self.errors, self.buffers, self.objects = ([], [], [], [])
        self.refs = {}
        self.endpoint_id, self.state, self.flow = (ENDPOINT, 1, 0)
        self.endpoint_volume, self.endpoint_muted = (0.75, 0)
        self.session_volume, self.session_muted = (0.5, 0)
        self.pid, self.pid_result, self.session_state = (1234, 0, 1)
        self.count, self.initialize_result, self.uninitialize_error = (1, 0, None)
        self.library = SimpleNamespace(**{name: Function(callback) for name, callback in (('CoInitializeEx', self.initialize), ('CoUninitialize', self.uninitialize), ('CoTaskMemFree', self.free), ('CoCreateInstance', self.create))})
        out_float = C.POINTER(subject.FLOAT)
        out_int = C.POINTER(subject.I32)
        out_uint = C.POINTER(subject.U32)
        qi = [C.POINTER(subject.GUID), subject.PPTR]
        self.simple = self.com('simple', {4: ([out_float], lambda p, out: self.scalar(out, self.session_volume)), 6: ([out_int], lambda p, out: self.scalar(out, self.session_muted))})
        self.details = self.com('details', {14: ([out_uint], self.process)})
        self.control = self.com('control', {0: (qi, self.query_control), 3: ([out_int], lambda p, out: self.scalar(out, self.session_state))})
        self.sessions = self.com('sessions', {3: ([out_int], lambda p, out: self.scalar(out, self.count)), 4: ([subject.I32, subject.PPTR], lambda p, index, out: self.out(out, self.control))})
        self.manager = self.com('manager', {5: ([subject.PPTR], lambda p, out: self.out(out, self.sessions))})
        self.volume = self.com('volume', {9: ([out_float], lambda p, out: self.scalar(out, self.endpoint_volume)), 15: ([out_int], lambda p, out: self.scalar(out, self.endpoint_muted))})
        self.endpoint = self.com('endpoint', {3: ([out_int], lambda p, out: self.scalar(out, self.flow))})
        self.device = self.com('device', {0: (qi, self.query_device), 3: ([C.POINTER(subject.GUID), subject.U32, subject.PTR, subject.PPTR], self.activate), 5: ([subject.PPTR], self.get_id), 6: ([out_uint], lambda p, out: self.scalar(out, self.state))})
        self.enumerator = self.com('enumerator', {5: ([C.c_wchar_p, subject.PPTR], self.get_device)})

    def com(self, name, methods):
        callbacks, table = ([], (subject.PTR * 20)())

        def unexpected(*args):
            self.errors.append('Unexpected native operation: ' + name)
            return -2147467259
        fallback = C.CFUNCTYPE(subject.HRESULT, subject.PTR)(unexpected)
        callbacks.append(fallback)
        for index in range(len(table)):
            table[index] = C.cast(fallback, subject.PTR).value

        def release(pointer):
            self.events.append('release:' + name)
            self.refs[pointer] -= 1
            return self.refs[pointer]
        for slot, (types, callback) in {**methods, 2: ([], release)}.items():

            def invoke(*args, callback=callback, label=f'{name}:{slot}'):
                self.events.append(label)
                try:
                    return callback(*args)
                except BaseException as error:
                    self.errors.append(repr(error))
                    return -2147467259
            native = C.CFUNCTYPE(subject.U32 if slot == 2 else subject.HRESULT, subject.PTR, *types)(invoke)
            callbacks.append(native)
            table[slot] = C.cast(native, subject.PTR).value
        instance = (subject.PTR * 1)(C.cast(table, subject.PTR).value)
        pointer = C.cast(instance, subject.PTR)
        self.objects.append((callbacks, table, instance, pointer))
        self.refs[pointer.value] = 0
        return pointer

    @staticmethod
    def scalar(output, value):
        output[0] = value
        return 0

    def out(self, output, pointer):
        C.cast(output, subject.PPTR)[0] = pointer
        self.refs[pointer.value] += 1
        return 0

    @staticmethod
    def iid(pointer):
        import uuid
        return str(uuid.UUID(bytes_le=C.string_at(pointer, 16))).lower()

    def initialize(self, reserved, mode):
        assert reserved is None and mode == 0
        self.events.append('initialize')
        return self.initialize_result

    def uninitialize(self):
        self.events.append('uninitialize')
        if self.uninitialize_error:
            raise self.uninitialize_error

    def free(self, pointer):
        self.events.append('free:id')

    def create(self, clsid, outer, context, iid, output):
        assert outer is None and context == 1
        assert self.iid(clsid) == 'bcde0395-e52f-467c-8e3d-c4579291692e'
        assert self.iid(iid) == 'a95664d2-9614-4f35-a746-de8db63617e6'
        return self.out(output, self.enumerator)

    def get_device(self, pointer, identity, output):
        assert identity == ENDPOINT
        return self.out(output, self.device)

    def get_id(self, pointer, output):
        raw = self.endpoint_id.encode('utf-16-le') + b'\x00\x00'
        value = (C.c_uint16 * (len(raw) // 2)).from_buffer_copy(raw)
        self.buffers.append(value)
        output[0] = C.cast(value, subject.PTR)
        return 0

    def query_device(self, pointer, iid, output):
        assert self.iid(iid) == '1be09788-6894-4089-8586-9a2a6c265ac5'
        return self.out(output, self.endpoint)

    def activate(self, pointer, iid, context, params, output):
        assert context == 1 and params is None
        identifier = self.iid(iid)
        target = {'5cdf2c82-841e-4546-9722-0cf74078229a': self.volume, '77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f': self.manager}[identifier]
        return self.out(output, target)

    def query_control(self, pointer, iid, output):
        identifier = self.iid(iid)
        target = {'bfb7ff88-7239-4fc9-8fa2-07c950be9c6d': self.details, '87ce5498-68d6-44e5-9215-6da47ef883d8': self.simple}[identifier]
        return self.out(output, target)

    def process(self, pointer, output):
        output[0] = self.pid
        return self.pid_result

    def observe(self):
        with patch.object(subject.sys, 'platform', 'win32'), patch.object(subject.ctypes, 'WinDLL', lambda *a, **k: self.library, create=True), patch.object(subject.ctypes, 'WINFUNCTYPE', C.CFUNCTYPE, create=True):
            result = subject.observe_audio_state(ENDPOINT, 1234)
        assert not self.errors
        assert all((value == 0 for value in self.refs.values()))
        return result

def check_actual_observer_vtables_retain_volume_mute_process_and_owned_cleanup():
    fake = FakeAudio()
    fake.endpoint_muted, fake.session_muted = (1, 1)
    result = fake.observe()
    assert result['status'] == 'PASS_READ_ONLY_OBSERVATION'
    assert result['audio_acceptance'] == 'NOT_ESTABLISHED'
    assert result['audio_settings_changed'] is False
    assert result['endpoint_volume'] == 0.75 and result['endpoint_muted'] is True
    assert result['expected_process_sessions'] == 1
    assert result['sessions'] == [dict(index=0, process_id=1234, process_id_hresult='0x00000000', single_process=True, expected_process=True, state='active', volume=0.5, muted=True)]
    assert fake.events[-1] == 'uninitialize'
    assert [event for event in fake.events if event.startswith('release:')] == ['release:simple', 'release:details', 'release:control', 'release:sessions', 'release:manager', 'release:volume', 'release:endpoint', 'release:device', 'release:enumerator']
    assert C.sizeof(subject.HRESULT) == C.sizeof(subject.U32) == C.sizeof(subject.I32) == 4
    assert C.sizeof(subject.GUID) == 16

def check_com_apartment_uninitializes_only_acquired_ownership(code, owned):
    fake = FakeAudio()
    fake.initialize_result = code
    assert fake.observe()['status'] == 'PASS_READ_ONLY_OBSERVATION'
    assert ('uninitialize' in fake.events) is owned

def check_inventory_refuses_outside_bound_before_any_session_walk(value):
    fake = FakeAudio()
    fake.count = value
    assert fake.observe()['status'] == 'DIAGNOSTIC_ERROR'
    assert 'sessions:4' not in fake.events

def check_wrong_or_overlong_native_id_is_freed_and_never_activated(identity):
    fake = FakeAudio()
    fake.endpoint_id = identity
    assert fake.observe()['status'] == 'DIAGNOSTIC_ERROR'
    assert 'free:id' in fake.events and 'device:3' not in fake.events

def check_native_invalid_values_remain_diagnostic_errors(attribute, value):
    fake = FakeAudio()
    setattr(fake, attribute, value)
    result = fake.observe()
    assert result['status'] == 'DIAGNOSTIC_ERROR'
    assert result['audio_acceptance'] == 'NOT_ESTABLISHED'

def check_nonzero_process_hresult_never_proves_single_process_ownership():
    fake = FakeAudio()
    fake.pid_result = 1
    result = fake.observe()
    assert result['status'] == 'PASS_READ_ONLY_OBSERVATION'
    assert result['expected_process_sessions'] == 0
    assert result['sessions'][0]['process_id'] == 1234
    assert result['sessions'][0]['single_process'] is False

def check_failed_process_hresult_keeps_failure_not_an_unsigned_success():
    fake = FakeAudio()
    fake.pid_result = -2147467259
    result = fake.observe()
    assert result['status'] == 'DIAGNOSTIC_ERROR'
    assert '0x80004005' in result['error']

def check_no_session_is_diagnostic_information_not_spoken_audio_success():
    fake = FakeAudio()
    fake.count = 0
    result = fake.observe()
    assert result['sessions'] == [] and result['expected_process_sessions'] == 0
    assert result['audio_acceptance'] == 'NOT_ESTABLISHED'

def check_cleanup_failure_cannot_create_successful_diagnostic_receipt():
    fake = FakeAudio()
    fake.uninitialize_error = OSError('synthetic cleanup failure')
    result = fake.observe()
    assert result['status'] == 'DIAGNOSTIC_ERROR'
    assert result['error'] == 'OSError: synthetic cleanup failure'

def check_primary_getter_failure_survives_secondary_cleanup_failure():
    fake = FakeAudio()
    fake.flow = 1
    fake.uninitialize_error = OSError('synthetic cleanup failure')
    result = fake.observe()
    assert 'not an active render endpoint' in result['error']
    assert result['error_notes'] == ['Native audio diagnostic cleanup also failed: synthetic cleanup failure']

def check_invalid_arguments_never_open_native_state(endpoint, pid):
    with patch.object(subject, '_NativeObservation') as constructor:
        result = subject.observe_audio_state(endpoint, pid)
    assert result['status'] == 'DIAGNOSTIC_ERROR'
    constructor.assert_not_called()

def check_non_windows_is_not_run_and_opens_no_native_state():
    with patch.object(subject.sys, 'platform', 'linux'), patch.object(subject, '_NativeObservation') as constructor:
        result = subject.observe_audio_state(ENDPOINT, 1234)
    assert result['status'] == 'NOT_RUN'
    constructor.assert_not_called()

def check_interrupt_is_not_hidden_as_a_diagnostic_result():
    with patch.object(subject.sys, 'platform', 'win32'), patch.object(subject, '_NativeObservation', side_effect=KeyboardInterrupt('stop')):
        with unittest.TestCase().assertRaisesRegex(KeyboardInterrupt, 'stop'):
            subject.observe_audio_state(ENDPOINT, 1234)

def check_references_cannot_be_operated_from_another_thread():
    native = subject._NativeObservation(ENDPOINT)
    native.thread = threading.get_ident() + 1
    with unittest.TestCase().assertRaisesRegex(subject.ObservationError, 'owning thread'):
        native._call(subject.PTR(1), 0, (), (), 'must not dereference')


class AudioObserverContracts(unittest.TestCase):
    def test_cleanup_interrupt_propagates_with_original_diagnostic_failure(self):
        fake = FakeAudio()
        fake.flow = 1
        interruption = KeyboardInterrupt('stop during owned cleanup')
        fake.uninitialize_error = interruption
        with self.assertRaises(KeyboardInterrupt) as caught:
            fake.observe()
        self.assertIs(caught.exception, interruption)
        self.assertIsInstance(interruption.__cause__, subject.ObservationError)
        self.assertIn('not an active render endpoint', str(interruption.__cause__))
        self.assertTrue(all(value == 0 for value in fake.refs.values()))

    def test_actual_observer_vtables_retain_volume_mute_process_and_owned_cleanup(self):
        check_actual_observer_vtables_retain_volume_mute_process_and_owned_cleanup()

    def test_com_apartment_uninitializes_only_acquired_ownership_01(self):
        check_com_apartment_uninitializes_only_acquired_ownership(0, True)

    def test_com_apartment_uninitializes_only_acquired_ownership_02(self):
        check_com_apartment_uninitializes_only_acquired_ownership(1, True)

    def test_com_apartment_uninitializes_only_acquired_ownership_03(self):
        check_com_apartment_uninitializes_only_acquired_ownership(-2147417850, False)

    def test_inventory_refuses_outside_bound_before_any_session_walk_01(self):
        check_inventory_refuses_outside_bound_before_any_session_walk(-1)

    def test_inventory_refuses_outside_bound_before_any_session_walk_02(self):
        check_inventory_refuses_outside_bound_before_any_session_walk(65)

    def test_wrong_or_overlong_native_id_is_freed_and_never_activated_01(self):
        check_wrong_or_overlong_native_id_is_freed_and_never_activated('another endpoint')

    def test_wrong_or_overlong_native_id_is_freed_and_never_activated_02(self):
        check_wrong_or_overlong_native_id_is_freed_and_never_activated('x' * 1025)

    def test_native_invalid_values_remain_diagnostic_errors_01(self):
        check_native_invalid_values_remain_diagnostic_errors('state', 2)

    def test_native_invalid_values_remain_diagnostic_errors_02(self):
        check_native_invalid_values_remain_diagnostic_errors('flow', 1)

    def test_native_invalid_values_remain_diagnostic_errors_03(self):
        check_native_invalid_values_remain_diagnostic_errors('endpoint_volume', float('nan'))

    def test_native_invalid_values_remain_diagnostic_errors_04(self):
        check_native_invalid_values_remain_diagnostic_errors('session_volume', 1.1)

    def test_native_invalid_values_remain_diagnostic_errors_05(self):
        check_native_invalid_values_remain_diagnostic_errors('endpoint_muted', 2)

    def test_native_invalid_values_remain_diagnostic_errors_06(self):
        check_native_invalid_values_remain_diagnostic_errors('session_muted', -1)

    def test_native_invalid_values_remain_diagnostic_errors_07(self):
        check_native_invalid_values_remain_diagnostic_errors('session_state', 3)

    def test_nonzero_process_hresult_never_proves_single_process_ownership(self):
        check_nonzero_process_hresult_never_proves_single_process_ownership()

    def test_failed_process_hresult_keeps_failure_not_an_unsigned_success(self):
        check_failed_process_hresult_keeps_failure_not_an_unsigned_success()

    def test_no_session_is_diagnostic_information_not_spoken_audio_success(self):
        check_no_session_is_diagnostic_information_not_spoken_audio_success()

    def test_cleanup_failure_cannot_create_successful_diagnostic_receipt(self):
        check_cleanup_failure_cannot_create_successful_diagnostic_receipt()

    def test_primary_getter_failure_survives_secondary_cleanup_failure(self):
        check_primary_getter_failure_survives_secondary_cleanup_failure()

    def test_invalid_arguments_never_open_native_state_01(self):
        check_invalid_arguments_never_open_native_state('default', 1234)

    def test_invalid_arguments_never_open_native_state_02(self):
        check_invalid_arguments_never_open_native_state('', 1234)

    def test_invalid_arguments_never_open_native_state_03(self):
        check_invalid_arguments_never_open_native_state('contains\nnewline', 1234)

    def test_invalid_arguments_never_open_native_state_04(self):
        check_invalid_arguments_never_open_native_state('x' * 1025, 1234)

    def test_invalid_arguments_never_open_native_state_05(self):
        check_invalid_arguments_never_open_native_state(ENDPOINT, True)

    def test_invalid_arguments_never_open_native_state_06(self):
        check_invalid_arguments_never_open_native_state(ENDPOINT, 0)

    def test_invalid_arguments_never_open_native_state_07(self):
        check_invalid_arguments_never_open_native_state(ENDPOINT, 2 ** 32)

    def test_non_windows_is_not_run_and_opens_no_native_state(self):
        check_non_windows_is_not_run_and_opens_no_native_state()

    def test_interrupt_is_not_hidden_as_a_diagnostic_result(self):
        check_interrupt_is_not_hidden_as_a_diagnostic_result()

    def test_references_cannot_be_operated_from_another_thread(self):
        check_references_cannot_be_operated_from_another_thread()


if __name__ == "__main__":
    unittest.main()
