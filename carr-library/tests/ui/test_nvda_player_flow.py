"""Pure evidence-admission tests; these do not claim Windows, NVDA or playback."""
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


def test_raw_winmm_diagnostic_distinguishes_shared_interface_from_unique_endpoints():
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

    def query(handle, command, first, second):
        index = handle.value or 0
        data = (values[index, size_commands.get(command, command)] + '\0').encode('utf-16-le')
        if command in size_commands:
            ctypes.cast(first, ctypes.POINTER(ctypes.c_uint32)).contents.value = len(data)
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
