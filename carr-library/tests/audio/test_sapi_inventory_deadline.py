"""Real owned helper lifetimes; controlled replies do not qualify native SAPI."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import engines


RECORD = dict(id='DESKTOP_EN_FIXTURE', name='Fixture desktop voice',
              language='en-US', version='fixture', default=True)
TOKEN = r'HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices\Tokens\DESKTOP_EN_FIXTURE'
VOICE_ID = 'sapi5:' + sha256(RECORD['id'].encode()).hexdigest()[:24]


@pytest.fixture
def owned_helpers(tmp_path, monkeypatch):
    """Keep the product's runner, request files, deadlines and family owner real."""
    executable = str(Path(sys.executable).resolve())
    monkeypatch.setattr(engines.sys, 'executable', executable)
    monkeypatch.setattr(engines, 'find_spec', lambda name: object())
    helper = tmp_path / 'inventory_helper.py'
    helper.write_text('''
import json
from pathlib import Path
import sys
import time
import wave

route, marker, delay, fail, request_path, reply_path, record_json, token, architecture = sys.argv[1:]
request = json.loads(sys.stdin.buffer.read() if route == 'powershell'
                     else Path(request_path).read_bytes())
Path(marker).write_text(request['operation'], encoding='utf-8')
if fail == 'yes':
    raise SystemExit(2)
time.sleep(float(delay))
record = json.loads(record_json)
if request['operation'] == 'voices':
    reply = [record] if route == 'powershell' else {
        'version': 1, 'adapter': 'native-comtypes', 'architecture': architecture,
        'voices': [{'token': token, 'name': record['name'], 'language': '409'}],
        'default_token': token}
else:
    with wave.open(request['output'], 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(24000)
        output.writeframes(b'\\x01\\x00' * 240)
    reply = {'complete': True, 'voice_id': record['id']} if route == 'powershell' else {
        'version': 1, 'adapter': 'native-comtypes', 'architecture': architecture,
        'status': 'rendered'}
raw = json.dumps(reply).encode('utf-8')
if route == 'powershell':
    sys.stdout.buffer.write(raw)
else:
    Path(reply_path).write_bytes(raw)
''', encoding='utf-8')
    settings = {'delay': {'powershell': 0, 'native': 0},
                'fail_primary': False, 'render_delay': 0}
    jobs = []
    original_start = engines.start_owned_process
    original_stop = engines.stop_owned_process

    def assert_closed():
        for job in jobs:
            assert job.process.poll() is not None, 'A prior inventory helper is still running.'
            assert getattr(job.process, '_carr_family_quiescent', False), (
                'A prior helper family was not closed before the next request.')

    def launch(command, **kwargs):
        # A fallback must not begin while its failed primary still owns a writer.
        assert_closed()
        if '-EncodedCommand' in command:
            route, request_path, reply_path = 'powershell', '', ''
            incoming = kwargs['stdin_file']
            position = incoming.tell()
            request = json.load(incoming)
            incoming.seek(position)
        else:
            assert Path(command[-3]).name == 'sapi_native_worker.py'
            route, request_path, reply_path = 'native', command[-2], command[-1]
            request = json.loads(Path(request_path).read_bytes())
        operation = request['operation']
        delay = settings['delay'][route] if operation == 'voices' else settings['render_delay']
        marker = tmp_path / f'{len(jobs)}-{route}.started'
        process = original_start([
            executable, '-I', '-B', str(helper), route, str(marker), str(delay),
            'yes' if route == 'powershell' and settings['fail_primary'] else 'no',
            str(request_path), str(reply_path), json.dumps(RECORD), TOKEN,
            str(struct.calcsize('P') * 8)], **kwargs)
        jobs.append(SimpleNamespace(route=route, operation=operation, process=process,
                                    marker=marker, request=request))
        return process

    monkeypatch.setattr(engines, 'start_owned_process', launch)
    try:
        yield SimpleNamespace(settings=settings, jobs=jobs, assert_closed=assert_closed)
    finally:
        for job in jobs:
            if not getattr(job.process, '_carr_family_quiescent', False):
                original_stop(job.process)


def adapter(*, native_fallback):
    engine = engines.SAPI5Engine(Path(sys.executable).resolve(), timeout=4,
                                native_fallback=native_fallback)
    # Assigning the public setting also makes the before-fix test exercise an
    # actual long-lived process instead of stopping at a missing keyword.
    engine.inventory_timeout = 1
    return engine


@pytest.mark.parametrize('timeout', [True, 0, -1, float('nan'), float('inf'), '1', 10 ** 1000],
                         ids=['bool', 'zero', 'negative', 'nan', 'infinity', 'string', 'overflow'])
def test_invalid_inventory_allowance_is_rejected_before_launch(timeout, monkeypatch):
    monkeypatch.setattr(engines, 'start_owned_process',
                        lambda *args, **kwargs: pytest.fail('Invalid allowance launched a helper.'))
    with pytest.raises(ValueError, match='timeout'):
        engines.SAPI5Engine(Path(sys.executable).resolve(), inventory_timeout=timeout)


def test_inventory_allowance_is_explicit_and_independent_of_synthesis():
    default = engines.SAPI5Engine(Path(sys.executable).resolve())
    assert default.inventory_timeout == 10
    assert default.timeout == 300
    configured = engines.SAPI5Engine(Path(sys.executable).resolve(), timeout=45,
                                    inventory_timeout=2.5)
    assert configured.inventory_timeout == 2.5
    assert configured.timeout == 45


def test_timed_out_primary_is_closed_before_real_fallback_request(owned_helpers):
    engine = adapter(native_fallback=True)
    owned_helpers.settings['delay']['powershell'] = 2.5
    voices = engine.voices()
    assert [job.route for job in owned_helpers.jobs] == ['powershell', 'native']
    assert owned_helpers.jobs[0].marker.read_text() == 'voices'
    assert owned_helpers.jobs[0].process.returncode != 0
    owned_helpers.assert_closed()
    assert [voice.id for voice in voices] == [VOICE_ID]
    assert engine._use_native is True
    assert engine._records[VOICE_ID]['native_token'] == TOKEN
    assert engine._default == VOICE_ID


@pytest.mark.parametrize('route', ['powershell', 'native'])
def test_inventory_timeout_reports_unavailable_after_cleanup_and_keeps_catalog(
        owned_helpers, route):
    engine = adapter(native_fallback=route == 'native')
    previous = engine._records = {'sapi5:prior': dict(RECORD, id='prior')}
    engine._default = 'sapi5:prior'
    owned_helpers.settings['fail_primary'] = route == 'native'
    owned_helpers.settings['delay'][route] = 2.5
    registry = engines.VoiceRegistry((engine,))
    assert registry.voices() == ()
    assert registry.notices == [{'engine': 'sapi5', 'available': False,
        'reason': 'The configured local engine could not enumerate usable voices.'}]
    assert owned_helpers.jobs[-1].route == route
    assert owned_helpers.jobs[-1].marker.read_text() == 'voices'
    assert owned_helpers.jobs[-1].process.returncode != 0
    owned_helpers.assert_closed()
    assert engine._records is previous
    assert engine._default == 'sapi5:prior'
    assert engine._use_native is False


def test_cancelled_inventory_closes_child_without_entering_fallback(owned_helpers, monkeypatch):
    engine = adapter(native_fallback=True)
    owned_helpers.settings['delay']['powershell'] = 2.5
    entered = []
    native_voices = engine._native_voices

    def observed_native(*, cancelled):
        entered.append(True)
        return native_voices(cancelled=cancelled)

    monkeypatch.setattr(engine, '_native_voices', observed_native)
    registry = engines.VoiceRegistry((engine,))
    with pytest.raises(InterruptedError):
        registry.voices(cancelled=lambda: any(job.marker.exists() for job in owned_helpers.jobs))
    assert entered == []
    assert len(owned_helpers.jobs) == 1
    assert owned_helpers.jobs[0].process.returncode != 0
    owned_helpers.assert_closed()
    assert registry.notices == []
    assert registry._voices is None
    assert engine._records == {}
    assert engine._default is None
    assert engine._use_native is False


@pytest.mark.parametrize('route', ['powershell', 'native'])
def test_complete_inventory_and_longer_synthesis_keep_normal_results(owned_helpers, tmp_path, route):
    engine = adapter(native_fallback=route == 'native')
    owned_helpers.settings['fail_primary'] = route == 'native'
    owned_helpers.settings['render_delay'] = 1.3  # Longer than inventory, within synthesis.
    voices = engine.voices()
    assert [voice.id for voice in voices] == [VOICE_ID]
    assert voices[0].available and voices[0].languages == ('en-US',)
    assert engine._use_native is (route == 'native')
    target = tmp_path / 'speech.wav'
    assert engine.synthesize('Literal local text.', target, voice=VOICE_ID) == target
    with wave.open(str(target), 'rb') as result:
        assert result.getframerate() == 24000
        assert result.getnframes() == 240
        assert result.readframes(240) == b'\x01\x00' * 240
    assert owned_helpers.jobs[-1].route == route
    assert owned_helpers.jobs[-1].operation == ('render' if route == 'native' else 'speak')
    owned_helpers.assert_closed()
