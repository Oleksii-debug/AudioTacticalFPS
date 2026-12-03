"""Installed desktop setup stays pinned, explicit and bound to the active library."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.native_checks import TARGET
from carr_library.ui import local_component_setup as setup


@pytest.fixture
def installed(tmp_path, monkeypatch):
    root = tmp_path / 'Resonance Application'
    environment = root / '.venv'
    (environment / 'Scripts').mkdir(parents=True)
    (environment / 'Scripts' / 'python.exe').write_bytes(b'synthetic interpreter; never executed')
    (environment / '.installation-complete').write_bytes(b'complete')
    inventory = {}
    for paths in setup._COMPONENTS.values():
        for relative in paths:
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            raw = ('synthetic source for ' + relative).encode('utf-8')
            target.write_bytes(raw)
            inventory[relative] = hashlib.sha256(raw).hexdigest()
    manifest = {
        'schema': 1, 'target': TARGET,
        'bundled_python': True, 'bundled_model': False, 'bundled_ocr': False,
        'files': inventory,
    }
    (root / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    library = tmp_path / 'Бібліотека з пробілами'
    library.mkdir()
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='win32', prefix=str(environment)))
    calls = []
    process = SimpleNamespace(pid=1234)
    def spawn(command, **options):
        calls.append((command, options))
        return process
    monkeypatch.setattr(setup, 'subprocess', SimpleNamespace(Popen=spawn))
    return root, library, calls, process


@pytest.mark.parametrize('language', [None, 'en', 'uk'])
def test_audio_uses_verified_installed_python_and_explicit_console_consent(installed, language):
    root, _, calls, process = installed
    assert setup.launch_component_setup('audio', ui_language=language) is process
    assert calls == [(
        [str(root / '.venv' / 'Scripts' / 'python.exe'), '-I', '-B', '-X', 'utf8',
         str(root / 'tools' / 'audio-setup' / 'setup_local_audio.py'),
         '--interactive', '--activate', *(['--language', language] if language is not None else []), '--pause'],
        {'cwd': str(root), 'shell': False, 'close_fds': True, 'creationflags': 0x10},
    )]


def test_voice_setup_receives_only_the_explicit_current_library(installed):
    root, library, calls, _ = installed
    setup.launch_component_setup('ukrainian_voices', library_root=library)
    command, options = calls[0]
    assert command == [
        str(root / '.venv' / 'Scripts' / 'python.exe'), '-I', '-B', '-X', 'utf8',
        str(root / 'tools' / 'ukrainian-voices' / 'setup_ukrainian_voices.py'),
        '--interactive', '--library', str(library), '--pause',
    ]
    assert options['shell'] is False
    assert '--download' not in command


def test_musicgen_setup_receives_the_current_library_and_keeps_explicit_consent(installed):
    root, library, calls, process = installed
    assert setup.launch_component_setup('musicgen', library_root=library) is process
    assert calls == [(
        [str(root / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8',
         str(root / 'tools/musicgen-setup/setup_local_musicgen.py'),
         '--interactive', '--library', str(library), '--pause'],
        {'cwd': str(root), 'shell': False, 'close_fds': True, 'creationflags': 0x10},
    )]
    assert '--download' not in calls[0][0]
    assert '--accept-personal-noncommercial' not in calls[0][0]


@pytest.mark.parametrize('component,index', [
    ('audio', 0), ('audio', 1), ('audio', 2),
    ('ukrainian_voices', 0), ('ukrainian_voices', 1), ('ukrainian_voices', 2),
    *[('musicgen', index) for index in range(4)],
    *[(component, index) for component in ('local_model_setup', 'local_model_start')
      for index in range(6)],
])
def test_changed_helper_or_source_lock_never_starts_a_process(installed, component, index):
    root, library, calls, _ = installed
    (root / setup._COMPONENTS[component][index]).write_bytes(b'altered')
    with pytest.raises(ValueError, match='changed'):
        setup.launch_component_setup(component,
            **({'library_root': library} if component in ('ukrainian_voices', 'musicgen') else {}))
    assert calls == []


@pytest.mark.parametrize('missing', [
    '.venv/.installation-complete', '.venv/Scripts/python.exe', 'bundle-manifest.json',
    'tools/audio-setup/prepare_ffmpeg_runtime.py',
])
def test_incomplete_installation_never_starts_setup(installed, missing):
    root, _, calls, _ = installed
    (root / missing).unlink()
    with pytest.raises((OSError, ValueError, RuntimeError)):
        setup.launch_component_setup('audio')
    assert calls == []


def test_missing_manifest_entry_is_not_admitted_as_an_unmanaged_helper(installed):
    root, _, calls, _ = installed
    path = root / 'bundle-manifest.json'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    del manifest['files']['tools/audio-setup/setup_local_audio.py']
    path.write_text(json.dumps(manifest), encoding='utf-8')
    with pytest.raises(ValueError, match='does not include'):
        setup.launch_component_setup('audio')
    assert calls == []


def test_oversized_helper_is_refused_before_hashing_or_startup(installed):
    root, _, calls, _ = installed
    path = root / setup._COMPONENTS['audio'][0]
    path.write_bytes(b'x' * (setup._MAX_HELPER_BYTES + 1))
    with pytest.raises(ValueError, match='byte budget'):
        setup.launch_component_setup('audio')
    assert calls == []


@pytest.mark.parametrize('component,library', [
    ('unknown', None), ('ukrainian_voices', None),
    ('ukrainian_voices', 'relative-library'), ('audio', 'unexpected-library'),
    ('musicgen', None), ('musicgen', 'relative-library'),
])
def test_invalid_operation_cannot_launch_an_arbitrary_program(installed, component, library):
    _, _, calls, _ = installed
    with pytest.raises(ValueError):
        setup.launch_component_setup(component, library_root=library)
    assert calls == []


def test_source_environment_does_not_find_a_helper_on_path(installed, monkeypatch):
    root, _, calls, _ = installed
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='win32', prefix=str(root / 'source-python')))
    with pytest.raises(RuntimeError, match='Install the application'):
        setup.launch_component_setup('audio')
    assert calls == []


def test_non_windows_desktop_has_a_clear_error(installed, monkeypatch):
    root, _, calls, _ = installed
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='linux', prefix=str(root / '.venv')))
    with pytest.raises(RuntimeError, match='installed Windows application'):
        setup.launch_component_setup('audio')
    assert calls == []


@pytest.mark.parametrize('component,action', [
    ('local_model_setup', '--interactive'),
    ('local_model_start', '--start-interactive'),
])
def test_model_commands_use_verified_controller_and_preserve_readable_console(installed, component, action):
    root, _, calls, process = installed
    assert setup.launch_component_setup(component) is process
    assert calls == [(
        [str(root / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8',
         str(root / 'tools/qwen-setup/setup_local_model.py'), action, '--pause'],
        {'cwd': str(root), 'shell': False, 'close_fds': True, 'creationflags': 0x10},
    )]


@pytest.mark.parametrize('component', ['local_model_setup', 'local_model_start'])
def test_model_commands_refuse_an_unrelated_library_argument(installed, component):
    _, library, calls, _ = installed
    with pytest.raises(ValueError, match='does not select'):
        setup.launch_component_setup(component, library_root=library)
    assert calls == []


@pytest.mark.parametrize('component,language', [
    ('audio', ''), ('audio', 'de'), ('audio', True),
    ('musicgen', 'uk'), ('ukrainian_voices', 'en'), ('local_model_setup', 'uk'),
])
def test_invalid_setup_language_never_starts_a_process(installed, component, language):
    _, library, calls, _ = installed
    with pytest.raises(ValueError, match='English or Ukrainian'):
        setup.launch_component_setup(component, ui_language=language,
            **({'library_root': library} if component in ('musicgen', 'ukrainian_voices') else {}))
    assert calls == []


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_studio_audio_setup_uses_the_actual_parent_language_without_implicit_download(installed, language):
    from carr_library.ui.audio_studio import AudioStudioDialog
    root, _, calls, process = installed
    view = object.__new__(AudioStudioDialog)
    view.parent = SimpleNamespace(ui_language=language)
    messages, errors = [], []
    view._message = lambda text, **options: messages.append((text, options))
    view._error = errors.append
    view.setup_local_audio()
    assert not errors and view._audio_setup_process is process
    command, options = calls[0]
    assert len(calls) == 1 and command[-5:] == ['--interactive', '--activate', '--language', language, '--pause']
    assert command[:5] == [str(root / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8']
    assert '--interactive' in command and '--download' not in command
    assert options['shell'] is False and options['creationflags'] == 0x10
    assert len(messages) == 1 and messages[0][1] == {'focus': True}
    assert messages[0][0].startswith('Встановлення аудіокомпонентів відкрито' if language == 'uk'
                                    else 'Audio setup is open')
    assert 'YES' in messages[0][0]
