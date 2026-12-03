"""Synthetic Windows route admission and reader status (not native speech)."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio import engines
from carr_library.ui import live_reading


@pytest.fixture
def system(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, 'os', SimpleNamespace(name='nt', environ={'SystemRoot': str(tmp_path)}))
    monkeypatch.setattr(engines, 'shutil', SimpleNamespace(which=lambda _: None))
    monkeypatch.setattr(engines, 'struct', SimpleNamespace(calcsize=lambda _: 8))
    def sapi(path, *, engine_id, native_fallback):
        return SimpleNamespace(id=engine_id, path=path, native_fallback=native_fallback)
    monkeypatch.setattr(engines, 'SAPI5Engine', sapi)
    monkeypatch.setattr(engines, 'PiperEngine', lambda *_: SimpleNamespace(id='piper'))
    return tmp_path


def install(root, directory):
    path = root / directory / 'WindowsPowerShell/v1.0/powershell.exe'
    path.parent.mkdir(parents=True)
    path.write_bytes(b'Not an executable; admission stub only.')
    return path


@pytest.mark.parametrize('present', [(), ('System32',), ('SysWOW64',), ('System32', 'SysWOW64')])
def test_system_route_status_is_explicit_and_never_confuses_sapi4(system, present):
    identities = {'System32': 'sapi5', 'SysWOW64': 'sapi5-32'}
    for directory in present:
        install(system, directory)
    registry = engines.default_registry()
    assert set(registry.engines) == {identities[directory] for directory in present}
    notices = {row['engine']: row for row in registry.notices}
    assert notices['sapi4']['available'] is False
    assert notices['sapi4']['reason'] == (
        'SAPI 4 needs an explicitly verified installed 32-bit voice. Open Local engine profiles, '
        'then Review installed SAPI 4. No voice is selected automatically.')
    for directory, identity in identities.items():
        if directory in present:
            assert identity not in notices
            engine = registry.engines[identity]
            assert engine.path == system / directory / 'WindowsPowerShell/v1.0/powershell.exe'
            assert engine.native_fallback is (identity == 'sapi5')
        else:
            assert notices[identity]['available'] is False
            assert 'PowerShell' in notices[identity]['reason']


@pytest.mark.parametrize('failure', [OSError('private local path'), ValueError('private local path'),
                                      engines.EngineUnavailable('private local path')])
@pytest.mark.parametrize('broken', ['sapi5', 'sapi5-32'])
def test_rejected_sapi_route_does_not_hide_other_local_engines(system, monkeypatch, failure, broken):
    for directory in ('System32', 'SysWOW64'):
        install(system, directory)
    original = engines.SAPI5Engine
    def admit(path, *, engine_id, native_fallback):
        if engine_id == broken:
            raise failure
        return original(path, engine_id=engine_id, native_fallback=native_fallback)
    monkeypatch.setattr(engines, 'SAPI5Engine', admit)
    registry = engines.default_registry(piper_executable='selected', piper_manifest='reviewed')
    assert set(registry.engines) == {'sapi5', 'sapi5-32', 'piper'} - {broken}
    notice, = [row for row in registry.notices if row['engine'] == broken]
    assert notice['available'] is False and 'admitted' in notice['reason']
    assert 'private local path' not in notice['reason']


def test_non_windows_discloses_both_sapi5_routes(system, monkeypatch):
    monkeypatch.setattr(engines, 'os', SimpleNamespace(name='posix'))
    registry = engines.default_registry()
    notices = {row['engine']: row for row in registry.notices}
    for identity in ('sapi5', 'sapi5-32'):
        assert notices[identity]['available'] is False and 'Windows' in notices[identity]['reason']
    assert 'sapi4' in notices and not registry.engines


class Choice:
    def __init__(self):
        self.items = []
        self.selection = -1
    def SetItems(self, items):
        self.items = list(items)
    def SetSelection(self, selection):
        self.selection = selection
    def GetSelection(self):
        return self.selection


def refresh(voices, notices, registered, *, language='en'):
    messages = []
    registry = SimpleNamespace(voices=Mock(return_value=tuple(voices)), notices=notices,
                               engines={identity: object() for identity in registered})
    reader = SimpleNamespace(registry=registry, ui_language=language, cancelled=Event(), guard=lambda: None,
        _stopped=lambda: False, player=SimpleNamespace(native=None), voice=Choice(), device=Choice(),
        wx=SimpleNamespace(NOT_FOUND=-1), _say=messages.append, closed=False, close_pending=False,
        cleanup_pending=False, future=None, session=None)
    reader.voice_rows = []
    reader._restore_choice = live_reading.LiveReadingDialog._restore_choice.__get__(reader)
    reader._work = lambda action, done: done(action())
    live_reading.LiveReadingDialog.reload(reader)
    registry.voices.assert_called_once_with(refresh=True, cancelled=reader._stopped)
    return reader, messages[-1]


def notice(identity, reason):
    return {'engine': identity, 'available': False, 'reason': reason}


def test_empty_reader_inventory_has_actionable_status_not_impossible_choice():
    reader, status = refresh([], [notice('sapi4', 'Legacy helper not supported.')], ['sapi5'])
    assert not reader.voice_rows and not reader.voice.items and reader.voice.selection == -1
    assert 'No usable local voices' in status and 'refresh' in status.lower()
    assert 'Choose one explicitly' not in status and 'No substitute' in status
    assert 'sapi4: Legacy helper not supported.' in status
    assert 'sapi5: No usable installed voices' in status


def test_reader_preserves_exact_engine_voice_locale_and_discloses_unavailable_ones():
    good = engines.Voice('sapi5:uk', 'Український', ('uk-UA',), 'sapi5')
    bad = engines.Voice('piper:en', 'English', ('en-US',), 'piper', available=False, reason='Model missing.')
    reader, status = refresh([good, bad], [notice('sapi4', 'Legacy helper missing.'),
        notice('sapi4', 'Legacy helper missing.'), notice('sapi5', 'Old enumeration failure.')],
        ['sapi5', 'piper'])
    assert reader.voice_rows == [good]
    assert reader.voice.items == ['Український — uk-UA — sapi5:uk']
    assert reader.voice.selection == -1 and reader.device.selection == 0
    assert '1 usable local voices' in status
    assert 'piper:en: Model missing.' in status
    assert status.count('sapi4: Legacy helper missing.') == 1
    assert 'Old enumeration failure' not in status


def test_voice_without_reason_is_disclosed_and_no_automatic_selection():
    unavailable = engines.Voice('dordiai-voices:uk', 'Local', ('uk',), 'dordiai-voices', available=False)
    reader, status = refresh([unavailable], [], ['dordiai-voices'])
    assert reader.voice_rows == [] and reader.voice.selection == -1
    assert 'dordiai-voices:uk: Voice unavailable.' in status


@pytest.mark.parametrize('language', ['en', 'uk', 'invalid'])
def test_unconfigured_sapi4_guidance_is_localized_in_reader_and_studio(system, language):
    from carr_library.ui.audio_studio import AudioStudioDialog
    registry = engines.default_registry()
    reason, = [row['reason'] for row in registry.notices if row['engine'] == 'sapi4']
    expected = ("Для SAPI 4 потрібна явна локальна перевірка встановленого 32-бітного голосу. Відкрийте «Профілі локальних рушіїв», потім «Перевірити встановлений SAPI 4». Голос не вибирається автоматично."
                if language == 'uk' else reason)
    reader, message = refresh([], registry.notices, [], language=language)
    assert 'sapi4: ' + expected in message
    assert reader.voice.selection == -1 and reader.voice_rows == []

    opaque = 'owner-engine: D:/Original {English} & voice.dat'
    raw = 'sapi4: ' + reason + '\n' + opaque
    messages = []
    studio = SimpleNamespace(parent=SimpleNamespace(ui_language=language),
        controller=SimpleNamespace(voice='', voices=Mock(return_value=()), voice_status=lambda: raw),
        voice=Choice(), cancelled=Event(), wx=SimpleNamespace(NOT_FOUND=-1),
        _message=lambda value, **kwargs: messages.append(value))
    studio._run = lambda label, operation, complete: complete(operation())
    AudioStudioDialog.reload_voices(studio)
    assert 'sapi4: ' + expected in messages[-1] and opaque in messages[-1]
    assert studio.voice_rows == []
    studio.controller.voices.assert_called_once_with(reload=False, cancelled=studio.cancelled.is_set)
