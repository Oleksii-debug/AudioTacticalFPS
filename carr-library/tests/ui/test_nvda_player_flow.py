"""Pure evidence-admission tests; these do not claim Windows, NVDA or playback."""
import ctypes
import importlib.util
import json
import math
from pathlib import Path
import random
import struct
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('player_flow_contract', ROOT / 'scripts/windows_nvda_player_smoke.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


@pytest.mark.parametrize('language,text', [
    ('en', 'Paused: original 12.5 / 60.0 seconds; prepared 10.0 seconds. '
           'Position: driver_reported; source mapping: estimated_after_time_stretch.'),
    ('uk', 'Призупинено: оригінал 12.5 / 60.0 с; підготовлений запис 10.0 с. '
           'Позиція: за даними драйвера; прив’язка до джерела: оцінка після зміни темпу або висоти тону.'),
])
def test_paused_status_waits_for_real_timer_value_before_exact_provider_speech(language, text):
    # Exact status values retained by run48338454488; the timer can publish
    # them after seek already reached its native paused frame.
    assert probe.PAUSED_STATUS_TEXT[language] == text
    old = text.replace('12.5', '11.7', 1)
    state = dict(value=old, state='paused', frame=240000, owned_foreground=True)
    receipt, accepted = {}, []

    def pump(predicate):
        for value, native_state, frame, foreground in (
                (old, 'paused', 240000, True), (text, 'playing', 240000, True),
                (text, 'paused', 239999, True), (text, 'paused', 240000, False),
                (text, 'paused', 240000, True)):
            state.update(value=value, state=native_state, frame=frame, owned_foreground=foreground)
            accepted.append(predicate())
            if accepted[-1]:
                return True
        return False

    probe.wait_paused_status(pump, lambda: dict(state), text, 240000, receipt)
    assert accepted == [False, False, False, False, True]
    assert receipt['before']['value'] == old and receipt['after'] == state
    assert receipt['settled'] is True and receipt['expected_text'] == text
    assert receipt['expected_frame'] == 240000
    support = probe.load_reader_support()
    row = dict(kind='speech', sequence=34, target_pid=81,
        text=[probe.LABELS[language]['status'], 'edit', 'read only', 'multi line', text.replace('/', 'слеш')],
        focus=dict(process_id=81, name=probe.LABELS[language]['status'], value=text, text_info=text,
                   role='EDITABLETEXT', states=['FOCUSED', 'READONLY']))
    assert support.spoken([row], 32, 81, text=probe.LABELS[language]['status'],
        name=probe.LABELS[language]['status'], native_text=text) is row
    assert support.spoken([row], 32, 81, text=probe.LABELS[language]['status'],
        name=probe.LABELS[language]['status'], native_text=old) is None


@pytest.mark.parametrize('value,state,frame,foreground', [
    ('stale pre-seek status', 'paused', 240000, True),
    ('exact paused status', 'playing', 240000, True),
    ('exact paused status', 'paused', 239999, True),
    ('exact paused status', 'paused', 240000.0, True),
    ('exact paused status', 'paused', 240000, False),
])
def test_paused_status_refuses_and_retains_wrong_value_state_frame_or_foreground(
        value, state, frame, foreground):
    actual = dict(value=value, state=state, frame=frame, owned_foreground=foreground)
    receipt = {}
    with pytest.raises(AssertionError, match='exact text, frame and owned foreground'):
        probe.wait_paused_status(lambda predicate: predicate(), lambda: dict(actual),
                                 'exact paused status', 240000, receipt)
    assert receipt['before'] == receipt['after'] == actual
    assert receipt['settled'] is False


def test_paused_status_needs_a_delivered_observation_inside_the_existing_event_pump():
    receipt = {}
    with pytest.raises(AssertionError, match='exact text, frame and owned foreground'):
        probe.wait_paused_status(lambda predicate: True,
            lambda: dict(value='exact paused status', state='paused', frame=240000, owned_foreground=True),
            'exact paused status', 240000, receipt)
    assert receipt['after'] is None and receipt['settled'] is False


@pytest.mark.parametrize('language,text,name', [
    ('en', 'Pause  слеш  resume  ', 'Pause / resume'),
    ('uk', 'Призупинити  слеш  продовжити (A)  ', 'Призупинити / продовжити (A)'),
])
def test_fixed_uk_pause_speech_keeps_full_caption_and_exact_native_provider(language, text, name):
    # Exact first speech parts retained by run48329642098, with synthetic owners.
    support = probe.load_reader_support()
    row = dict(kind='speech', sequence=5, target_pid=81, text=[text, 'button  '],
               focus=dict(process_id=81, name=name))
    caption = probe.PAUSE_SPOKEN_CAPTIONS[language]
    assert name == probe.LABELS[language]['pause'][1]
    assert probe.spoken_button_caption(support, [row], 4, 81, caption=caption, name=name) is row
    assert probe.spoken_button_caption(support, [row], 5, 81, caption=caption, name=name) is None
    assert probe.spoken_button_caption(support, [row], 4, 82, caption=caption, name=name) is None
    assert probe.spoken_button_caption(support, [row], 4, 81, caption=caption, name='other') is None


@pytest.mark.parametrize('text', ['Pause', 'resume', 'Pause slash resume', 'Pause / resume',
                                 'NotPause слеш resume', 'Pause слеш resumeLater'])
def test_pause_speech_never_accepts_partial_words_or_another_symbol_pronunciation(text):
    support = probe.load_reader_support()
    row = dict(kind='speech', sequence=5, target_pid=81, text=[text, 'button  '],
               focus=dict(process_id=81, name='Pause / resume'))
    assert probe.spoken_button_caption(support, [row], 4, 81,
        caption=probe.PAUSE_SPOKEN_CAPTIONS['en'], name='Pause / resume') is None


def test_native_input_waits_for_deferred_value_focus_and_foreground():
    state = dict(value=1.0, intended_focus=False, owned_foreground=True)
    receipt, accepted = {}, []

    def pump(predicate):
        for value, focus, foreground in ((1.0, False, True), (1.25, False, True),
                                         (1.25, True, False), (1.25, True, True)):
            state.update(value=value, intended_focus=focus, owned_foreground=foreground)
            accepted.append(predicate())
            if accepted[-1]:
                return True
        return False

    probe.wait_native_input(pump, lambda: dict(state), 1.25, receipt)
    assert accepted == [False, False, False, True]
    assert receipt['before'] == dict(value=1.0, intended_focus=False, owned_foreground=True)
    assert receipt['after'] == dict(value=1.25, intended_focus=True, owned_foreground=True)
    assert receipt['settled'] is True and receipt['expected'] == 1.25


@pytest.mark.parametrize('value,focus,foreground', [(1.0, True, True), ('1.25', True, True),
                                                  (1.25, False, True), (1.25, True, False)])
def test_native_input_timeout_retains_exact_observed_refusal(value, focus, foreground):
    state = dict(value=value, intended_focus=focus, owned_foreground=foreground)
    receipt = {}
    with pytest.raises(AssertionError, match='exact value and intended owned focus'):
        probe.wait_native_input(lambda predicate: predicate(), lambda: dict(state), 1.25, receipt)
    assert receipt['before'] == receipt['after'] == state
    assert receipt['settled'] is False


def test_native_input_wait_cannot_pass_without_a_delivered_observation():
    receipt = {}
    with pytest.raises(AssertionError, match='exact value and intended owned focus'):
        probe.wait_native_input(lambda predicate: True,
                                lambda: dict(value=1.25, intended_focus=True, owned_foreground=True),
                                1.25, receipt)
    assert receipt['after'] is None and receipt['settled'] is False


@pytest.mark.parametrize('literal', ['12.5', '12,5'])
def test_native_source_time_input_retains_the_exact_typed_locale_literal(literal):
    state = dict(value='', intended_focus=False, owned_foreground=True)
    receipt = {}

    def pump(predicate):
        state.update(value=literal, intended_focus=True)
        return predicate()

    probe.wait_native_input(pump, lambda: dict(state), literal, receipt)
    assert receipt['expected'] == receipt['after']['value'] == literal
    assert receipt['settled'] is True


def signal(frequencies=(523, 733, 997, 1423, 1877, 2333), *, cycles=3, speed=1.25, amplitude=.18):
    # Independent generator with no production fixture/matcher calls.
    rate = 8000
    result = []
    for _ in range(cycles):
        for frequency in frequencies:
            result.extend(amplitude * math.sin(2 * math.pi * frequency * i / rate)
                          for i in range(round(.35 * rate / speed)))
            result.extend([0.] * round(.15 * rate / speed))
    return result


def test_ordered_player_code_survives_latency_gain_and_background_noise():
    rng = random.Random(24)
    samples = [rng.uniform(-.003, .003) for _ in range(2131)]
    samples.extend(value + rng.uniform(-.003, .003) for value in signal(amplitude=.08))
    result = probe.match_tone_sequence(samples, 8000)
    assert result['status'] == 'PASS'
    assert result['cycles'] == 2
    assert [row['tone'] for row in result['matched_groups']] == list(range(6)) * 2
    assert result['matched_groups'][0]['start'] >= .24
    assert all(row['windows'] >= 4 for row in result['matched_groups'])
    assert result['physical_hearing'] == 'NOT_RUN'


@pytest.mark.parametrize('samples', [
    signal(cycles=1),
    signal((733, 523, 997, 1423, 1877, 2333)),
    signal((523, 733, 997, 1423, 1877, 2417)),
    signal((523,) * 6),
    signal(speed=.75),
    signal(amplitude=.001),
    [0.] * 80000,
    [random.Random(i).uniform(-.3, .3) for i in range(80000)],
    [sum(.02 * math.sin(2 * math.pi * (147 + 3 * math.sin(i / 1800)) * h * i / 8000)
         for h in range(1, 8)) for i in range(80000)],
])
def test_nonzero_noise_speechlike_wrong_partial_or_mistimed_audio_cannot_qualify(samples):
    with pytest.raises(AssertionError, match='two complete ordered'):
        probe.match_tone_sequence(samples, 8000)


def test_nonfinite_sample_and_invalid_declared_speed_refuse_acceptance():
    with pytest.raises(AssertionError, match='Nonfinite'):
        probe.match_tone_sequence([math.nan] * 8000, 8000)
    for value in (0, math.nan, math.inf, True, 4.1):
        with pytest.raises(AssertionError, match='signature speed'):
            probe.match_tone_sequence([], 8000, speed=value)


def device(index=0, endpoint='opaque-native-endpoint', **changes):
    return dict(index=index, endpoint_id=endpoint, interface='opaque-device-interface',
                name='Same Friendly Name', **changes)


def test_endpoint_binding_uses_opaque_identity_not_friendly_name_or_default():
    other, selected = device(0, 'unrelated'), device(1)
    assert probe.select_explicit_device([other, selected], 'OPAQUE-NATIVE-ENDPOINT') == selected
    assert probe.select_explicit_device([other, selected], 'opaque-native-endpoint') is not selected
    with pytest.raises(AssertionError, match='no unique'):
        probe.select_explicit_device([other], 'opaque-native-endpoint')
    with pytest.raises(AssertionError, match='explicit'):
        probe.select_explicit_device([selected], 'default')


@pytest.mark.parametrize('rows', [
    [], [device(), device(1)], [device(), device(0, 'other')],
    [device(True)], [device(-1)], [device(128)],
    [{**device(), 'interface': ''}], [{**device(), 'endpoint_id': None}],
])
def test_absent_ambiguous_or_incomplete_endpoint_never_selects_an_output(rows):
    with pytest.raises(AssertionError):
        probe.select_explicit_device(rows, 'opaque-native-endpoint')


def test_native_endpoint_size_and_terminator_are_verified():
    raw = 'opaque-\u0410'.encode('utf-16-le') + b'\0\0'
    assert probe.endpoint_text(raw) == 'opaque-\u0410'
    for invalid in (b'', b'\0\0', raw[:-1], raw[:-2], b'a\0\0\0b\0\0\0', b'\0\xd8\0\0'):
        with pytest.raises((AssertionError, UnicodeError)):
            probe.endpoint_text(invalid)


@pytest.fixture
def native_player_inventory(monkeypatch):
    """Exercise the probe's real ctypes calls with bounded native-memory fixtures."""
    from carr_library.audio import playback, playback_devices

    state = SimpleNamespace(calls=[], inventories=0, endpoint={0: 'other-endpoint', 1: 'chosen-endpoint'},
                            interface='shared-adapter-interface', failure=None, size_override='valid',
                            endpoint_raw=None, second_change=None, now=100., expire=False, count=2,
                            buffers={})
    actual_addressof = ctypes.addressof

    def retained_address(value):
        address = actual_addressof(value)
        state.buffers[address] = value
        return address

    class Message:
        def __call__(self, handle, command, first, second):
            index = handle.value or 0
            state.calls.append((index, command))
            assert command in (0x80c, 0x80d, 2065, 2066)
            if state.expire:
                state.now = 103.
            if index == 1 and command == state.failure:
                return 8
            is_endpoint = command in (2065, 2066)
            value = state.endpoint[index] if is_endpoint else state.interface
            if state.inventories == 2 and state.second_change == ('endpoint' if is_endpoint else 'interface'):
                value += '-changed'
            raw = value.encode('utf-16-le') + b'\0\0'
            if is_endpoint and index == 1 and state.endpoint_raw is not None:
                raw = state.endpoint_raw
            if command in (0x80d, 2066):
                assert second == 0
                expected_type = ctypes.c_size_t if is_endpoint else ctypes.c_uint32
                # Assert the allocation before a full-width native write.
                assert type(state.buffers[first]) is expected_type
                if index == 1 and is_endpoint and state.size_override is None:
                    return 0  # Successful API result without an actual size write.
                size = (state.size_override if index == 1 and is_endpoint
                        and state.size_override != 'valid' else len(raw))
                ctypes.cast(first, ctypes.POINTER(expected_type)).contents.value = size
            else:
                assert second >= len(raw)
                ctypes.memmove(first, raw, len(raw))
            return 0

    native = SimpleNamespace(waveOutMessage=Message())
    def dll(name, *, winmode):
        assert name == 'winmm.dll' and winmode == 0x0800
        return native

    def player_devices():
        state.inventories += 1
        name = 'Same friendly name'
        if state.inventories == 2 and state.second_change == 'name':
            name += ' changed'
        rows = tuple(playback.OutputDevice(index, name, 2, True) for index in range(state.count))
        return tuple(reversed(rows)) if state.inventories == 2 and state.second_change == 'order' else rows

    def monitoring_devices(**kwargs):
        raise AssertionError('The separate monitoring/rebind API is not the player route.')

    monkeypatch.setattr(playback, 'output_devices', player_devices)
    monkeypatch.setattr(playback_devices, 'output_devices', monitoring_devices)
    monkeypatch.setattr(probe.ctypes, 'WinDLL', dll, raising=False)
    monkeypatch.setattr(probe.ctypes, 'addressof', retained_address)
    monkeypatch.setattr(probe.sys, 'platform', 'win32')
    monkeypatch.setattr(probe, 'monotonic', lambda: state.now)
    state.native = native
    return state


def test_actual_player_inventory_binds_unique_endpoint_when_adapter_interfaces_match(native_player_inventory):
    state, receipt = native_player_inventory, {}
    observed = probe.observe_player_device('chosen-endpoint', receipt=receipt)
    assert observed is receipt and state.inventories == observed['observation_passes'] == 2
    assert observed['inventory_api'] == 'carr_library.audio.playback.output_devices'
    assert observed['inventory'] == observed['verified_inventory']
    assert [row['interface'] for row in observed['inventory']] == ['shared-adapter-interface'] * 2
    assert [row['endpoint_id'] for row in observed['inventory']] == ['other-endpoint', 'chosen-endpoint']
    selected = observed['selected']
    assert selected['index'] == 1 and selected['name'] == 'Same friendly name'
    assert selected['channels'] == 2 and selected['sample_accurate_position'] is True
    assert selected['interface_query'] == dict(size_result=0, id_result=0,
        bytes=len(('shared-adapter-interface' + '\0').encode('utf-16-le')), value='shared-adapter-interface')
    assert selected['endpoint_query'] == dict(size_result=0, id_result=0,
        bytes=len(('chosen-endpoint' + '\0').encode('utf-16-le')), value='chosen-endpoint')
    assert state.calls == [(index, command) for _ in range(2) for index in range(2)
                           for command in (0x80d, 0x80c, 2066, 2065)]
    assert state.native.waveOutMessage.argtypes == [ctypes.c_void_p, ctypes.c_uint32,
                                                    ctypes.c_size_t, ctypes.c_size_t]


def test_native_duplicate_endpoint_is_refused_and_raw_inventory_is_retained(native_player_inventory):
    state, receipt = native_player_inventory, {}
    state.endpoint[0] = state.endpoint[1]
    with pytest.raises(AssertionError, match='no unique'):
        probe.observe_player_device('chosen-endpoint', receipt=receipt)
    assert receipt['observation_passes'] == 2 and 'selected' not in receipt
    assert len(receipt['inventory']) == len(receipt['verified_inventory']) == 2
    assert all(row['endpoint_id'] == 'chosen-endpoint' for row in receipt['inventory'])


@pytest.mark.parametrize('command', [0x80d, 0x80c, 2066, 2065])
def test_native_identity_query_failure_never_falls_back_to_name_or_first_device(native_player_inventory, command):
    state, receipt = native_player_inventory, {}
    state.failure = command
    with pytest.raises(AssertionError, match='no unique|stable interface'):
        probe.observe_player_device('chosen-endpoint', receipt=receipt)
    assert 'selected' not in receipt and receipt['observation_passes'] == 2
    query = receipt['inventory'][1]['endpoint_query' if command in (2065, 2066) else 'interface_query']
    assert query['size_result' if command in (0x80d, 2066) else 'id_result'] == 8
    assert query['value'] is None


@pytest.mark.parametrize('size', [None, 0, 1, 3, 4098])
def test_native_endpoint_size_must_be_written_bounded_and_aligned(native_player_inventory, size):
    state, receipt = native_player_inventory, {}
    state.size_override = size
    with pytest.raises(AssertionError, match='identity byte count'):
        probe.observe_player_device('chosen-endpoint', receipt=receipt)
    assert (1, 2065) not in state.calls and 'selected' not in receipt
    assert receipt['inventory'][1]['endpoint_query']['bytes'] == (0 if size is None else size)


@pytest.mark.parametrize('raw', [b'\x61\0\x62\0', b'\0\xd8\0\0', b'\x61\0\0\0\x62\0\0\0'])
def test_native_endpoint_requires_complete_valid_utf16_identity(native_player_inventory, raw):
    state, receipt = native_player_inventory, {}
    state.endpoint_raw = raw
    with pytest.raises((AssertionError, UnicodeError)):
        probe.observe_player_device('chosen-endpoint', receipt=receipt)
    assert 'selected' not in receipt and receipt['inventory'][1]['endpoint_query']['value'] is None


@pytest.mark.parametrize('changed', ['endpoint', 'interface', 'name', 'order'])
def test_any_native_inventory_change_between_passes_refuses_binding(native_player_inventory, changed):
    state, receipt = native_player_inventory, {}
    state.second_change = changed
    with pytest.raises(AssertionError, match='complete WinMM player inventory changed'):
        probe.observe_player_device('chosen-endpoint', receipt=receipt)
    assert state.inventories == receipt['observation_passes'] == 2
    assert receipt['inventory'] != receipt['verified_inventory'] and 'selected' not in receipt


def test_expired_native_query_never_issues_the_next_device_query(native_player_inventory):
    state, receipt = native_player_inventory, {}
    state.expire = True
    with pytest.raises(AssertionError, match='time budget'):
        probe.observe_player_device('chosen-endpoint', receipt=receipt)
    assert state.calls == [(0, 0x80d)] and 'selected' not in receipt
    assert receipt['inventory'][0]['interface_query']['size_result'] == 0


def test_excessive_actual_player_inventory_is_refused_before_string_queries(native_player_inventory):
    state = native_player_inventory
    state.count = 129
    with pytest.raises(AssertionError, match='bounded real WinMM player inventory'):
        probe.observe_player_device('chosen-endpoint')
    assert not state.calls


def make_wave(path, samples, *, floating=False):
    code = 'f' if floating else 'h'
    values = samples if floating else [round(v * 32767) for v in samples]
    # Actual retained WASAPI files may use IEEE float, unlike wave.open's PCM path.
    data = b''.join(struct.pack('<' + code * 2, value, value) for value in values)
    width = 4 if floating else 2
    descriptor = struct.pack('<HHIIHHH', 3 if floating else 1, 2, 8000,
                             8000 * 2 * width, 2 * width, 8 * width, 0)
    body = b'WAVEfmt ' + struct.pack('<I', len(descriptor)) + descriptor
    body += b'data' + struct.pack('<I', len(data)) + data
    path.write_bytes(b'RIFF' + struct.pack('<I', len(body)) + body)


@pytest.mark.parametrize('floating', [False, True])
def test_real_capture_format_decoder_preserves_pcm_and_float_tone_code(tmp_path, floating):
    output = tmp_path / 'actual-format.wav'
    make_wave(output, signal(), floating=floating)
    samples, rate, descriptor = probe.captured_mono(output, probe.load_reader_support())
    assert descriptor['kind'] == ('float' if floating else 'pcm')
    assert descriptor['channels'] == 2
    assert descriptor['analyzed_channel'] == 0
    assert probe.match_tone_sequence(samples, rate)['status'] == 'PASS'


def test_capture_decoder_refuses_truncation_and_nonfinite_ieee_pcm(tmp_path):
    output = tmp_path / 'bad.wav'
    support = probe.load_reader_support()
    make_wave(output, [0., math.nan], floating=True)
    with pytest.raises(AssertionError, match='nonfinite'):
        probe.captured_mono(output, support)
    make_wave(output, signal(cycles=1))
    output.write_bytes(output.read_bytes()[:-2])
    with pytest.raises(AssertionError, match='complete RIFF'):
        probe.captured_mono(output, support)


@pytest.mark.parametrize('failure', [False, True])
def test_scenario_hook_is_restored_and_owned_lifecycle_remains_the_authority(failure):
    original = object()
    args, report = object(), {'status': 'FAIL'}
    observed = []
    def lifecycle(actual_args, actual_report):
        assert actual_args is args and actual_report is report
        assert support.exercise_reader is not original
        observed.append('actual existing lifecycle delegated')
        if failure:
            raise RuntimeError('owned lifecycle failed')
    support = SimpleNamespace(exercise_reader=original, run=lifecycle)
    if failure:
        with pytest.raises(RuntimeError, match='owned lifecycle failed'):
            probe.run_owned(args, report, support=support)
    else:
        probe.run_owned(args, report, support=support)
    assert observed == ['actual existing lifecycle delegated']
    assert support.exercise_reader is original
    assert report['status'] == 'FAIL'  # Pure delegation is not actual acceptance.


def test_main_keeps_failure_even_after_a_late_lifecycle_error(monkeypatch, tmp_path):
    def failing(args, report):
        report['status'] = 'PASS'
        raise RuntimeError('owned cleanup did not finish')
    monkeypatch.setattr(probe, 'run_owned', failing)
    path = tmp_path / 'result.json'
    code = probe.main(['--nvda-receipt', str(tmp_path / 'receipt.json'), '--source-commit', 'a' * 40,
                       '--mode', 'source', '--require-uninstalled', '--ui-language', 'uk',
                       '--report', str(path)])
    result = json.loads(path.read_text())
    assert code == 1 and result['status'] == 'FAIL'
    assert 'owned cleanup did not finish' in result['error']
    assert result['automated_nvda'] == 'NOT_RUN'
    assert result['physical_keyboard'] == 'NOT_RUN'


def test_raw_winmm_diagnostic_distinguishes_shared_interface_from_unique_endpoints(monkeypatch):
    import ctypes
    from carr_library.audio import playback_devices as devices

    values = {
        (i, devices.DRV_QUERYDEVICEINTERFACE): 'shared-interface'
        for i in range(2)
    }
    values.update({(0, probe.DRV_QUERYFUNCTIONINSTANCEID): 'other-endpoint',
                   (1, probe.DRV_QUERYFUNCTIONINSTANCEID): 'owned-endpoint'})
    size_commands = {
        devices.DRV_QUERYDEVICEINTERFACESIZE: devices.DRV_QUERYDEVICEINTERFACE,
        probe.DRV_QUERYFUNCTIONINSTANCEIDSIZE: probe.DRV_QUERYFUNCTIONINSTANCEID,
    }

    buffers = {}
    actual_addressof = ctypes.addressof

    def retained_address(value):
        address = actual_addressof(value)
        buffers[address] = value
        return address

    monkeypatch.setattr(probe.ctypes, 'addressof', retained_address)

    def query(handle, command, first, second):
        index = handle.value or 0
        data = (values[index, size_commands.get(command, command)] + '\0').encode('utf-16-le')
        if command in size_commands:
            expected_type = (ctypes.c_size_t if command == probe.DRV_QUERYFUNCTIONINSTANCEIDSIZE
                             else ctypes.c_uint32)
            assert type(buffers[first]) is expected_type
            ctypes.cast(first, ctypes.POINTER(expected_type)).contents.value = len(data)
        else:
            assert second == len(data)
            ctypes.memmove(first, data, len(data))
        return 0

    result = probe.observe_raw_winmm(lambda: 2, query, 'owned-endpoint')
    assert result['status'] == 'OBSERVED_NOT_ACCEPTED'
    assert result['stable'] and result['duplicate_interfaces'] == 1
    assert result['duplicate_endpoints'] == 0 and result['owned_endpoint_matches'] == 1
    assert result['first'][1]['endpoint']['matches_owned_endpoint']
    assert 'shared-interface' not in json.dumps(result)
    values[0, probe.DRV_QUERYFUNCTIONINSTANCEID] = 'owned-endpoint'
    ambiguous = probe.observe_raw_winmm(lambda: 2, query, 'owned-endpoint')
    assert ambiguous['duplicate_endpoints'] == 1 and ambiguous['owned_endpoint_matches'] == 2


def test_raw_winmm_diagnostic_retains_native_refusals_and_rejects_unwritten_sizes():
    from carr_library.audio import playback_devices as devices

    def query(handle, command, first, second):
        if command == devices.DRV_QUERYDEVICEINTERFACESIZE:
            return 0  # Successful return without a written size is not a valid buffer.
        assert command == probe.DRV_QUERYFUNCTIONINSTANCEIDSIZE
        return 8

    result = probe.observe_raw_winmm(lambda: 1, query, 'owned-endpoint')
    row = result['first'][0]
    assert row['interface']['error'] == 'invalid extent'
    assert row['endpoint']['size_result'] == 8
    assert row['endpoint']['fingerprint'] is None
    assert result['owned_endpoint_matches'] == 0
