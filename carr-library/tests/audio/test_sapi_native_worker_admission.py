"""Exercise the isolated worker's real request files; native COM is a test double."""
import json
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

from carr_library.audio import sapi_native_worker as worker


REQUEST = b'{"version":1,"operation":"voices"}'
SUCCESS = {'version': 1, 'adapter': 'native-comtypes', 'status': 'fixture'}
FAILURE = {'version': 1, 'status': 'failed', 'phase': 'validating-request',
           'error': 'invalid-request'}
MIXED = 'За́мок, замо́к. New York 42. <speak>literal</speak>\nҐанок.'


def paths(tmp_path, raw=REQUEST):
    request, reply = tmp_path / 'request.json', tmp_path / 'reply.json'
    request.write_bytes(raw)
    return request, reply


def record_operation(monkeypatch):
    seen = []

    def operate(data, phase):
        seen.append(data)
        return SUCCESS

    monkeypatch.setattr(worker, '_operate', operate)
    return seen


def invoke(request, reply):
    return worker.main([str(request), str(reply)])


def mutate_after_admission(monkeypatch, request, mutate):
    regular = worker._regular
    armed = True

    def checked(path, *, directory=False):
        nonlocal armed
        info = regular(path, directory=directory)
        if armed and path == request and not directory:
            armed = False
            mutate()
        return info

    monkeypatch.setattr(worker, '_regular', checked)


@pytest.mark.parametrize('mutation', ['replace', 'truncate', 'hardlink', 'symlink'])
def test_changed_request_after_path_admission_never_reaches_native_operation(
        tmp_path, monkeypatch, mutation):
    request, reply = paths(tmp_path, REQUEST + b' ' * 128)
    alternative = tmp_path / 'alternative.json'
    alternative.write_bytes(request.read_bytes())
    seen = record_operation(monkeypatch)

    def mutate():
        if mutation == 'replace':
            os.replace(alternative, request)
        elif mutation == 'truncate':
            request.write_bytes(REQUEST)
        else:
            request.unlink()
            try:
                if mutation == 'hardlink':
                    os.link(alternative, request)
                else:
                    request.symlink_to(alternative)
            except OSError as exc:
                pytest.skip('Filesystem does not support this link fixture: ' + str(exc))

    mutate_after_admission(monkeypatch, request, mutate)
    assert invoke(request, reply) == 1
    assert seen == []
    assert json.loads(reply.read_bytes()) == FAILURE


def test_worker_reads_at_most_the_budget_plus_one(tmp_path, monkeypatch):
    request, reply = paths(tmp_path)
    seen = record_operation(monkeypatch)
    real_fdopen = os.fdopen
    real_read_bytes = Path.read_bytes
    requests = []

    class Metered:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def fileno(self):
            return self.stream.fileno()

        def read(self, size=-1):
            requests.append(size)
            return self.stream.read(size)

    def tracked_fdopen(*args, **kwargs):
        return Metered(real_fdopen(*args, **kwargs))

    def tracked_read_bytes(path):
        if path == request:
            requests.append(-1)
        return real_read_bytes(path)

    monkeypatch.setattr(os, 'fdopen', tracked_fdopen)
    monkeypatch.setattr(Path, 'read_bytes', tracked_read_bytes)
    assert invoke(request, reply) == 0
    assert seen == [{'version': 1, 'operation': 'voices'}]
    assert requests == [worker._MAX_REQUEST + 1]


def test_growth_after_open_is_rejected_before_decode(tmp_path, monkeypatch):
    request, reply = paths(tmp_path)
    seen = record_operation(monkeypatch)
    real_fdopen = os.fdopen
    real_read_bytes = Path.read_bytes
    read_sizes = []

    def grow():
        with request.open('ab') as stream:
            stream.write(b' ' * (worker._MAX_REQUEST + 1))

    class Growing:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def fileno(self):
            return self.stream.fileno()

        def read(self, size=-1):
            grow()
            read_sizes.append(size)
            return self.stream.read(size)

    def growing_read_bytes(path):
        if path == request:
            grow()
            read_sizes.append(-1)
        return real_read_bytes(path)

    monkeypatch.setattr(os, 'fdopen', lambda *args, **kwargs: Growing(real_fdopen(*args, **kwargs)))
    monkeypatch.setattr(Path, 'read_bytes', growing_read_bytes)
    assert invoke(request, reply) == 1
    assert seen == []
    assert read_sizes == [worker._MAX_REQUEST + 1]
    assert json.loads(reply.read_bytes()) == FAILURE


@pytest.mark.parametrize('mutation', ['same-size-write', 'replace', 'path-identity'])
def test_request_drift_after_read_prevents_native_operation(tmp_path, monkeypatch, mutation):
    request, reply = paths(tmp_path)
    seen = record_operation(monkeypatch)
    real_fdopen = os.fdopen
    real_read_bytes = Path.read_bytes
    regular = worker._regular
    initial = request.stat()
    substitute = tmp_path / 'replacement.json'
    substitute.write_bytes(REQUEST)
    replacement_denied = False
    path_drift = False

    def checked(path, *, directory=False):
        if path_drift and path == request and not directory:
            # Exercise the descriptor/path identity check even where the OS
            # denies replacing an open file. Return a real different inode.
            return regular(substitute)
        return regular(path, directory=directory)

    def drift():
        nonlocal replacement_denied, path_drift
        if mutation == 'same-size-write':
            changed = b'{"operation":"voices","version":1}'
            assert len(changed) == len(REQUEST)
            request.write_bytes(changed)
            os.utime(request, ns=(initial.st_atime_ns, initial.st_mtime_ns + 2_000_000_000))
        elif mutation == 'path-identity':
            path_drift = True
        else:
            try:
                os.replace(substitute, request)
            except OSError as exc:
                if os.name != 'nt' or getattr(exc, 'winerror', None) not in (5, 32):
                    raise
                # Windows CRT handles generally deny delete sharing. A denied
                # mutation is not request drift; verify the admitted object
                # really stayed intact and the operation uses its exact bytes.
                replacement_denied = True
                assert worker._same_request(regular(request), initial)
                assert real_read_bytes(request) == REQUEST
                assert real_read_bytes(substitute) == REQUEST

    class Drifting:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def fileno(self):
            return self.stream.fileno()

        def read(self, size=-1):
            raw = self.stream.read(size)
            drift()
            return raw

    def drifting_read_bytes(path):
        raw = real_read_bytes(path)
        if path == request:
            drift()
        return raw

    monkeypatch.setattr(worker, '_regular', checked)
    monkeypatch.setattr(os, 'fdopen', lambda *args, **kwargs: Drifting(real_fdopen(*args, **kwargs)))
    monkeypatch.setattr(Path, 'read_bytes', drifting_read_bytes)
    result = invoke(request, reply)
    if replacement_denied:
        assert mutation == 'replace'
        assert result == 0
        assert seen == [{'version': 1, 'operation': 'voices'}]
        assert json.loads(real_read_bytes(reply)) == SUCCESS
    else:
        assert result == 1
        assert seen == []
        assert json.loads(real_read_bytes(reply)) == FAILURE


def test_exact_request_size_boundary(tmp_path, monkeypatch):
    request, reply = paths(tmp_path, REQUEST.ljust(worker._MAX_REQUEST, b' '))
    seen = record_operation(monkeypatch)
    assert invoke(request, reply) == 0
    assert len(seen) == 1
    reply.unlink()
    request.write_bytes(REQUEST.ljust(worker._MAX_REQUEST + 1, b' '))
    assert invoke(request, reply) == 2
    assert len(seen) == 1
    assert not reply.exists()


@pytest.mark.parametrize('raw', [b'{"version":1,"version":1,"operation":"voices"}',
                                b'{"version":NaN,"operation":"voices"}', b'\xff', b''])
def test_malformed_request_has_sanitized_failure(tmp_path, monkeypatch, raw):
    request, reply = paths(tmp_path, raw)
    seen = record_operation(monkeypatch)
    assert invoke(request, reply) == 1
    assert seen == []
    assert json.loads(reply.read_bytes()) == FAILURE


def test_render_request_preserves_mixed_literal_unicode(tmp_path, monkeypatch):
    data = {'version': 1, 'operation': 'render', 'token': 'fixture:uk', 'text': MIXED,
            'output': str(tmp_path / 'speech.wav'), 'rate': -3, 'volume': 60,
            'punctuation': True}
    request, reply = paths(tmp_path, json.dumps(data, ensure_ascii=False).encode('utf-8'))
    seen = record_operation(monkeypatch)
    assert invoke(request, reply) == 0
    assert seen == [data]
    assert json.loads(reply.read_bytes()) == SUCCESS


class FakeToken:
    def __init__(self, identity, name, language):
        self.Id = identity
        self.name = name
        self.language = language

    def GetDescription(self, _):
        return self.name

    def GetAttribute(self, attribute):
        return {'Language': self.language, 'Vendor': 'Fixture'}[attribute]


class FakeTokens:
    def __init__(self, tokens):
        self.tokens = tokens
        self.Count = len(tokens)

    def Item(self, index):
        return self.tokens[index]


@pytest.fixture
def fake_com(monkeypatch):
    # Patch only the worker's os reference, not the process-wide os.name.
    monkeypatch.setattr(worker, 'os', SimpleNamespace(name='nt'))
    tokens = [FakeToken('fixture:uk', 'Український', '422'),
              FakeToken('fixture:en', 'English', '409')]
    calls = []
    speaker = SimpleNamespace(Voice=tokens[1], GetVoices=lambda *_: FakeTokens(tokens),
                              Speak=lambda text, flags: calls.append(('speak', text, flags)))
    stream = SimpleNamespace(Open=lambda *args: calls.append(('open', *args)),
                             Close=lambda: calls.append(('close',)))
    fmt = SimpleNamespace()
    client = ModuleType('comtypes.client')
    com = ModuleType('comtypes')
    com.client = client
    com.CLSCTX_INPROC_SERVER = 1
    com.COMError = type('COMError', (Exception,), {})
    objects = {'SAPI.SpVoice': speaker, 'SAPI.SpFileStream': stream, 'SAPI.SpAudioFormat': fmt}
    client.CreateObject = lambda name, **_: objects[name]
    monkeypatch.setitem(sys.modules, 'comtypes', com)
    monkeypatch.setitem(sys.modules, 'comtypes.client', client)
    return tokens, speaker, stream, fmt, calls


def test_com_contract_enumerates_exact_token_language_and_default(fake_com):
    _, _, _, _, calls = fake_com
    phase = ['fixture']
    result = worker._operate({'operation': 'voices'}, phase)
    assert [(v['token'], v['language']) for v in result['voices']] == [
        ('fixture:uk', '422'), ('fixture:en', '409')]
    assert result['default_token'] == 'fixture:en'
    assert calls == []


@pytest.mark.parametrize('punctuation,flags', [(False, 16), (True, 80)])
def test_com_contract_uses_exact_voice_and_literal_flags(fake_com, punctuation, flags):
    tokens, speaker, stream, fmt, calls = fake_com
    phase = ['fixture']
    result = worker._operate({'operation': 'render', 'token': 'fixture:uk', 'text': MIXED,
                              'output': 'fixture.wav', 'rate': -2, 'volume': 73,
                              'punctuation': punctuation}, phase)
    assert result['status'] == 'rendered'
    assert speaker.Voice is tokens[0]
    assert speaker.AudioOutputStream is stream
    assert (speaker.Rate, speaker.Volume, fmt.Type) == (-2, 73, 26)
    assert calls == [('open', 'fixture.wav', 3, False), ('speak', MIXED, flags), ('close',)]


def test_com_contract_missing_voice_does_not_fall_back(fake_com):
    _, speaker, _, _, calls = fake_com
    phase = ['fixture']
    with pytest.raises(ValueError, match='no longer available'):
        worker._operate({'operation': 'render', 'token': 'missing'}, phase)
    assert speaker.Voice.Id == 'fixture:en'
    assert calls == []


@pytest.mark.parametrize('when', ['selection', 'synthesis'])
def test_com_contract_refuses_silent_voice_substitution(fake_com, monkeypatch, when):
    tokens, speaker, stream, fmt, calls = fake_com
    client = sys.modules['comtypes.client']
    original_factory = client.CreateObject

    class SubstitutingSpeaker:
        def __init__(self):
            self._voice = tokens[1]
            self.GetVoices = speaker.GetVoices

        @property
        def Voice(self):
            return self._voice

        @Voice.setter
        def Voice(self, selected):
            self._voice = tokens[1] if when == 'selection' else selected

        def Speak(self, text, flags):
            calls.append(('speak', text, flags))
            self._voice = tokens[1]

    proxy = SubstitutingSpeaker()
    monkeypatch.setattr(client, 'CreateObject',
                        lambda name, **kwargs: proxy if name == 'SAPI.SpVoice'
                        else original_factory(name, **kwargs))
    phase = ['fixture']
    with pytest.raises(ValueError, match='requested voice|voice changed'):
        worker._operate({'operation': 'render', 'token': 'fixture:uk', 'text': MIXED,
                         'output': 'fixture.wav', 'rate': -2, 'volume': 73,
                         'punctuation': False}, phase)
    assert calls[0] == ('open', 'fixture.wav', 3, False)
    assert calls[-1] == ('close',)
    assert any(call[0] == 'speak' for call in calls) is (when == 'synthesis')
    assert proxy.Voice.Id == 'fixture:en'
