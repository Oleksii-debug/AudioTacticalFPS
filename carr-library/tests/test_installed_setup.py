"""Real file/lease admission for the fixed shipped setup; no helper executes."""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library import installed_setup as setup
from carr_library.installation_lease import installation_lease


@pytest.fixture
def installed(tmp_path, monkeypatch):
    root = tmp_path / 'Resonance' / 'app'
    environment = root / '.venv'
    executable = environment / 'Scripts/python.exe'
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b'Synthetic interpreter identity; never executed.')
    (environment / '.installation-complete').touch()
    module = environment / 'Lib/site-packages/carr_library/installed_setup.py'
    module.parent.mkdir(parents=True)
    module.write_bytes(b'Synthetic installed origin; never imported.')
    (root / 'runtime').mkdir()
    files = {}
    for name in sorted(set(setup.REQUIRED) | {setup.SETUP_DIRECTORY + '/runtime-notices/LICENSE.txt'}):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = ('Synthetic unexecuted setup asset: ' + name).encode('utf-8')
        path.write_bytes(data)
        files[name] = sha256(data).hexdigest()
    manifest = dict(schema=1, target='Windows x64 / CPython 3.11', bundled_python=True,
                    bundled_model=False, bundled_ocr=False, files=files)
    (root / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='win32', prefix=str(environment),
        base_prefix=str(root / 'runtime'), executable=str(executable)))
    monkeypatch.setattr(setup, '__file__', str(module))
    return root


def managed(root):
    (root.parent / 'managed-install.ini').write_text('[installation]\nstate=complete\n', encoding='utf-8')
    (root.parent / 'installation.lease').touch()


def test_build_identifier_follows_running_copy_not_another_installation(installed, tmp_path, monkeypatch):
    managed(installed)
    other = tmp_path / 'Previous version'
    other.mkdir()
    path = installed / 'bundle-manifest.json'
    original = json.loads(path.read_bytes())
    (other / path.name).write_text(json.dumps(dict(original, source_commit='f' * 40)))
    monkeypatch.chdir(other)
    monkeypatch.setenv('CARR_PROGRAM_DIR', str(other))
    for commit in ('0123abcde4567890' + '0' * 24, 'a' * 40):
        raw = json.dumps(dict(original, source_commit=commit)).encode()
        path.write_bytes(raw)
        assert setup.installed_build_id() == commit[:12]
        assert path.read_bytes() == raw
    (installed / '.venv/.installation-complete').unlink()
    assert setup.installed_build_id() is None


@pytest.mark.parametrize('bad', ['legacy', 'invalid', 'duplicate', 'partial', 'missing', 'broken-marker'])
def test_unavailable_build_does_not_display_an_invented_or_unchecked_id(installed, bad):
    path = installed / 'bundle-manifest.json'
    record = json.loads(path.read_bytes())
    if bad == 'invalid':
        path.write_text(json.dumps(dict(record, source_commit='a' * 40 + '\nInjected line')))
    elif bad == 'duplicate':
        path.write_text('{"source_commit":"' + 'b' * 40 + '",' +
                        json.dumps(dict(record, source_commit='a' * 40))[1:])
    elif bad == 'partial':
        path.write_text(json.dumps(dict(source_commit='0' * 40)))
    elif bad == 'missing':
        path.unlink()
    elif bad == 'broken-marker':
        managed(installed)
        path.write_text(json.dumps(dict(record, source_commit='d' * 40)))
        (installed.parent / 'managed-install.ini').write_text('state=complete\n')
    assert setup.installed_build_id() is None


def test_fixed_launcher_is_dispatched_with_the_actual_application_lease_held(installed):
    managed(installed)
    before = {path: path.read_bytes() for path in installed.rglob('*') if path.is_file()}
    calls = []

    def open_native(path):
        assert path == str(installed / setup.LAUNCHER)
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with installation_lease(installed.parent, exclusive=True):
                pytest.fail('A maintenance writer overlapped the setup handoff.')
        calls.append(path)
        return True

    assert setup.open_ukrainian_voice_setup(open_native) == installed / setup.LAUNCHER
    assert calls == [str(installed / setup.LAUNCHER)]
    assert {path: path.read_bytes() for path in before} == before
    with installation_lease(installed.parent, exclusive=True):
        pass  # The handoff did not leak a new lease after returning.


def test_existing_maintenance_owner_prevents_setup_dispatch(installed):
    managed(installed)
    opened = Mock(return_value=True)
    with installation_lease(installed.parent, exclusive=True):
        with pytest.raises(setup.SetupUnavailable, match='could not be verified'):
            setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()


def test_portable_installed_copy_keeps_the_existing_launcher_path(installed):
    opened = Mock(return_value=True)
    setup.open_ukrainian_voice_setup(opened)
    opened.assert_called_once_with(str(installed / setup.LAUNCHER))


@pytest.mark.parametrize('changed', ['launcher', 'helper', 'unlisted', 'linked'])
def test_changed_setup_is_never_opened(installed, tmp_path, changed):
    helper = installed / setup.SETUP_DIRECTORY / 'setup_local_piper.py'
    if changed == 'launcher':
        (installed / setup.LAUNCHER).write_text('Changed command.', encoding='utf-8')
    elif changed == 'helper':
        helper.write_text('Changed setup.', encoding='utf-8')
    elif changed == 'unlisted':
        (helper.parent / 'unlisted.py').write_text('Unlisted source.', encoding='utf-8')
    else:
        (tmp_path / 'linked-setup.py').hardlink_to(helper)
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable, match='could not be verified'):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()


@pytest.mark.parametrize('missing', ['setup_local_piper.py', 'native-runtime/pe-compatibility.json',
                                    'native-runtime/README.txt'])
def test_absent_shipped_helper_is_reported_as_not_installed(installed, missing):
    path = installed / 'bundle-manifest.json'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    del manifest['files'][setup.SETUP_DIRECTORY + '/' + missing]
    path.write_text(json.dumps(manifest), encoding='utf-8')
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable, match='not installed'):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()


@pytest.mark.parametrize('wrong', ['source', 'interpreter', 'base_runtime', 'platform', 'incomplete'])
def test_only_the_completed_running_windows_installation_can_supply_setup(installed, monkeypatch, wrong):
    if wrong == 'source':
        monkeypatch.setattr(setup, '__file__', str(installed.parent / 'source/installed_setup.py'))
    elif wrong == 'interpreter':
        setup.sys.executable = str(installed.parent / 'another/python.exe')
    elif wrong == 'base_runtime':
        setup.sys.base_prefix = str(installed.parent / 'another/runtime')
    elif wrong == 'platform':
        setup.sys.platform = 'linux'
    else:
        (installed / '.venv/.installation-complete').unlink()
    # Neither a plausible CWD nor a configured data-protection root authorizes
    # another installation's executable files.
    monkeypatch.chdir(installed)
    monkeypatch.setenv('CARR_PROGRAM_DIR', str(installed))
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()


def test_rejected_native_open_does_not_report_setup_as_started(installed):
    opened = Mock(return_value=False)
    with pytest.raises(setup.SetupUnavailable, match='Windows could not open'):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_called_once_with(str(installed / setup.LAUNCHER))


def test_fixed_setup_byte_budget_is_checked_before_payload_read(installed, monkeypatch):
    launcher = installed / setup.LAUNCHER
    monkeypatch.setattr(setup, 'MAX_SETUP_BYTES', launcher.stat().st_size - 1)
    read, opened_paths = setup.verified_reader, []
    def observe(path):
        opened_paths.append(path)
        return read(path)
    monkeypatch.setattr(setup, 'verified_reader', observe)
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable, match='could not be verified'):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()
    assert opened_paths == [installed / 'bundle-manifest.json']


MODEL_FILES = (
    'SetupLocalModel.cmd', 'StartLocalModel.cmd',
    'tools/qwen-setup/setup_local_model.py', 'tools/qwen-setup/source-lock.json',
    'tools/qwen-setup/LLAMA_LICENSE.txt', 'tools/qwen-setup/LLVM_LICENSE.txt',
    'tools/qwen-setup/QWEN_LICENSE.txt', 'tools/qwen-setup/QWEN_MODEL_CARD.md',
)


@pytest.fixture
def model_installed(installed):
    manifest_path = installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    for name in MODEL_FILES:
        path = installed / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = ('Synthetic unexecuted local model asset: ' + name).encode('utf-8')
        path.write_bytes(raw)
        manifest['files'][name] = sha256(raw).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    return installed


@pytest.mark.parametrize('action, launcher', [
    (setup.open_local_model_setup, 'SetupLocalModel.cmd'),
    (setup.open_local_model_start, 'StartLocalModel.cmd'),
])
def test_model_command_keeps_fixed_dispatch_and_actual_application_lease(model_installed, action, launcher):
    managed(model_installed)
    before = {path: path.read_bytes() for path in model_installed.rglob('*') if path.is_file()}
    calls = []

    def open_native(path):
        assert path == str(model_installed / launcher)
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with installation_lease(model_installed.parent, exclusive=True):
                pytest.fail('A maintenance writer overlapped the model handoff.')
        calls.append(path)
        return True

    assert action(open_native) == model_installed / launcher
    assert calls == [str(model_installed / launcher)]
    assert {path: path.read_bytes() for path in before} == before
    with installation_lease(model_installed.parent, exclusive=True):
        pass


@pytest.mark.parametrize('missing', MODEL_FILES)
def test_model_handoff_requires_the_complete_shipped_support_graph(model_installed, missing):
    manifest_path = model_installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    del manifest['files'][missing]
    (model_installed / missing).unlink()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    opened = Mock(return_value=True)
    for action in (setup.open_local_model_setup, setup.open_local_model_start):
        with pytest.raises(setup.SetupUnavailable) as error:
            action(opened)
        assert str(error.value) == setup.MODEL_NOT_INSTALLED
    opened.assert_not_called()


@pytest.mark.parametrize('changed', [
    'StartLocalModel.cmd', 'tools/qwen-setup/source-lock.json', 'tools/qwen-setup/unlisted.py',
])
def test_model_setup_refuses_changed_companion_or_support_files(model_installed, changed):
    (model_installed / changed).write_bytes(b'Changed or unlisted; must never execute.')
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_local_model_setup(opened)
    assert str(error.value) == setup.MODEL_NOT_VERIFIED
    opened.assert_not_called()


@pytest.mark.parametrize('action', [setup.open_local_model_setup, setup.open_local_model_start])
def test_model_commands_explain_an_unsupported_source_copy(model_installed, action):
    setup.sys.platform = 'linux'
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable) as error:
        action(opened)
    assert str(error.value) == setup.MODEL_NOT_INSTALLED
    opened.assert_not_called()


def test_model_start_never_dispatches_under_an_existing_maintenance_owner(model_installed):
    managed(model_installed)
    opened = Mock(return_value=True)
    with installation_lease(model_installed.parent, exclusive=True):
        with pytest.raises(setup.SetupUnavailable) as error:
            setup.open_local_model_start(opened)
    assert str(error.value) == setup.MODEL_NOT_VERIFIED
    opened.assert_not_called()


def test_rejected_model_open_retains_an_explicit_failure(model_installed):
    opened = Mock(return_value=False)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_local_model_start(opened)
    assert str(error.value) == setup.MODEL_NOT_OPENED
    opened.assert_called_once_with(str(model_installed / 'StartLocalModel.cmd'))


AUDIO_FILES = (
    'SetupLocalAudio.cmd', 'tools/audio-setup/setup_local_audio.py',
    'tools/audio-setup/prepare_ffmpeg_runtime.py',
    'tools/audio-setup/audio-runtime/source-lock.json',
)


@pytest.fixture
def audio_installed(installed):
    manifest_path = installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    for name in AUDIO_FILES:
        path = installed / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = ('Synthetic unexecuted audio setup asset: ' + name).encode('utf-8')
        path.write_bytes(raw)
        manifest['files'][name] = sha256(raw).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    return installed


def test_audio_command_keeps_fixed_dispatch_and_actual_application_lease(audio_installed):
    managed(audio_installed)
    before = {path: path.read_bytes() for path in audio_installed.rglob('*') if path.is_file()}
    calls = []

    def open_native(path):
        assert path == str(audio_installed / 'SetupLocalAudio.cmd')
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with installation_lease(audio_installed.parent, exclusive=True):
                pytest.fail('A maintenance writer overlapped the audio handoff.')
        calls.append(path)
        return True

    assert setup.open_local_audio_setup(open_native) == audio_installed / 'SetupLocalAudio.cmd'
    assert calls == [str(audio_installed / 'SetupLocalAudio.cmd')]
    assert {path: path.read_bytes() for path in before} == before
    with installation_lease(audio_installed.parent, exclusive=True):
        pass


@pytest.mark.parametrize('missing', AUDIO_FILES)
def test_audio_handoff_requires_the_shipped_preparer_and_lock(audio_installed, missing):
    manifest_path = audio_installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    del manifest['files'][missing]
    (audio_installed / missing).unlink()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_local_audio_setup(opened)
    assert str(error.value) == setup.AUDIO_NOT_INSTALLED
    opened.assert_not_called()


@pytest.mark.parametrize('changed', ['preparer', 'unlisted', 'linked'])
def test_audio_setup_refuses_changed_or_unlisted_support(audio_installed, tmp_path, changed):
    preparer = audio_installed / 'tools/audio-setup/prepare_ffmpeg_runtime.py'
    if changed == 'preparer':
        preparer.write_bytes(b'Changed setup; must not execute.')
    elif changed == 'unlisted':
        preparer.with_name('unlisted.py').write_bytes(b'Unlisted source; must not execute.')
    else:
        (tmp_path / 'linked-audio-setup.py').hardlink_to(preparer)
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_local_audio_setup(opened)
    assert str(error.value) == setup.AUDIO_NOT_VERIFIED
    opened.assert_not_called()


def test_audio_setup_never_overlaps_an_existing_maintenance_owner(audio_installed):
    managed(audio_installed)
    opened = Mock(return_value=True)
    with installation_lease(audio_installed.parent, exclusive=True):
        with pytest.raises(setup.SetupUnavailable) as error:
            setup.open_local_audio_setup(opened)
    assert str(error.value) == setup.AUDIO_NOT_VERIFIED
    opened.assert_not_called()


@pytest.mark.parametrize('wrong', ['source', 'platform'])
def test_audio_command_explains_an_unsupported_copy(audio_installed, monkeypatch, wrong):
    if wrong == 'source':
        monkeypatch.setattr(setup, '__file__', str(audio_installed.parent / 'source/installed_setup.py'))
    else:
        setup.sys.platform = 'linux'
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_local_audio_setup(opened)
    assert str(error.value) == setup.AUDIO_NOT_INSTALLED
    opened.assert_not_called()


def test_audio_open_failure_is_not_reported_as_started(audio_installed):
    opened = Mock(return_value=False)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_local_audio_setup(opened)
    assert str(error.value) == setup.AUDIO_NOT_OPENED
    opened.assert_called_once_with(str(audio_installed / 'SetupLocalAudio.cmd'))


TRANSLATOR_FILES = (
    'SetupLocalTranslator.cmd', 'StartLocalTranslator.cmd',
    'tools/hymt3-setup/setup_local_translation.py', 'tools/hymt3-setup/source-lock.json',
    'tools/hymt3-setup/resonance_hymt3_protocol.py',
    'tools/hymt3-setup/resonance_hymt3_bridge.py', 'tools/hymt3-setup/NOTICES.txt',
)


@pytest.fixture
def translator_installed(installed):
    manifest_path = installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    for name in TRANSLATOR_FILES:
        path = installed / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = ('Synthetic unexecuted translator setup asset: ' + name).encode('utf-8')
        path.write_bytes(raw)
        manifest['files'][name] = sha256(raw).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    return installed


@pytest.mark.parametrize('action, launcher', [
    (setup.open_local_translator_setup, 'SetupLocalTranslator.cmd'),
    (setup.open_local_translator_start, 'StartLocalTranslator.cmd'),
], ids=['prepare', 'start'])
def test_translator_fixed_handoff_holds_the_real_installation_lease(translator_installed, action, launcher):
    managed(translator_installed)
    before = {path: path.read_bytes() for path in translator_installed.rglob('*') if path.is_file()}
    calls = []

    def open_native(path):
        assert path == str(translator_installed / launcher)
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with installation_lease(translator_installed.parent, exclusive=True):
                pytest.fail('A maintenance writer overlapped the translator handoff.')
        calls.append(path)
        return True

    assert action(open_native) == translator_installed / launcher
    assert calls == [str(translator_installed / launcher)]
    assert {path: path.read_bytes() for path in before} == before
    with installation_lease(translator_installed.parent, exclusive=True):
        pass


@pytest.mark.parametrize('missing', TRANSLATOR_FILES, ids=['support-' + str(n) for n in range(len(TRANSLATOR_FILES))])
def test_translator_requires_all_fixed_launchers_and_support(translator_installed, missing):
    manifest_path = translator_installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    del manifest['files'][missing]
    (translator_installed / missing).unlink()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    opened = Mock(return_value=True)
    for action in (setup.open_local_translator_setup, setup.open_local_translator_start):
        with pytest.raises(setup.SetupUnavailable) as error:
            action(opened)
        assert str(error.value) == setup.TRANSLATOR_NOT_INSTALLED
    opened.assert_not_called()


@pytest.mark.parametrize('changed', ['lock', 'unlisted', 'linked'])
def test_translator_rejects_changed_or_extra_executable_graph(translator_installed, tmp_path, changed):
    target = translator_installed / 'tools/hymt3-setup/source-lock.json'
    if changed == 'lock':
        target.write_bytes(b'Edited acquisition profile')
    elif changed == 'unlisted':
        target.with_name('unlisted.py').write_bytes(b'Unlisted code; never execute.')
    else:
        (tmp_path / 'linked-translator-lock').hardlink_to(target)
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_local_translator_start(opened)
    assert str(error.value) == setup.TRANSLATOR_NOT_VERIFIED
    opened.assert_not_called()


def test_translator_start_refuses_active_maintenance(translator_installed):
    managed(translator_installed)
    opened = Mock(return_value=True)
    with installation_lease(translator_installed.parent, exclusive=True):
        with pytest.raises(setup.SetupUnavailable) as error:
            setup.open_local_translator_start(opened)
    assert str(error.value) == setup.TRANSLATOR_NOT_VERIFIED
    opened.assert_not_called()


CPU_VOICE_FILES = (
    'SetupCpuVoice.cmd', 'tools/omnivoice-cpu-setup/setup_omnivoice_cpu.py',
    'tools/omnivoice-cpu-setup/omnivoice-cpu-runtime.json',
    'tools/omnivoice-cpu-setup/README_UK.txt',
)


@pytest.fixture
def cpu_voice_installed(installed):
    manifest_path = installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    for name in CPU_VOICE_FILES:
        path = installed / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = ('Synthetic unexecuted CPU setup asset: ' + name).encode('utf-8')
        path.write_bytes(raw)
        manifest['files'][name] = sha256(raw).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    return installed


def test_cpu_voice_fixed_handoff_holds_the_real_installation_lease(cpu_voice_installed):
    managed(cpu_voice_installed)
    before = {path: path.read_bytes() for path in cpu_voice_installed.rglob('*') if path.is_file()}
    calls = []

    def open_native(path):
        assert path == str(cpu_voice_installed / 'SetupCpuVoice.cmd')
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with installation_lease(cpu_voice_installed.parent, exclusive=True):
                pytest.fail('A maintenance writer overlapped CPU voice setup.')
        calls.append(path)
        return True

    assert setup.open_cpu_voice_setup(open_native) == cpu_voice_installed / 'SetupCpuVoice.cmd'
    assert calls == [str(cpu_voice_installed / 'SetupCpuVoice.cmd')]
    assert {path: path.read_bytes() for path in before} == before
    with installation_lease(cpu_voice_installed.parent, exclusive=True):
        pass


@pytest.mark.parametrize('missing', CPU_VOICE_FILES)
def test_cpu_voice_handoff_requires_fixed_complete_support(cpu_voice_installed, missing):
    manifest_path = cpu_voice_installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    del manifest['files'][missing]
    (cpu_voice_installed / missing).unlink()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_cpu_voice_setup(opened)
    assert str(error.value) == setup.CPU_VOICE_NOT_INSTALLED
    opened.assert_not_called()


@pytest.mark.parametrize('changed', ['manifest', 'unlisted', 'linked'])
def test_cpu_voice_handoff_rejects_changed_or_extra_graph(cpu_voice_installed, tmp_path, changed):
    target = cpu_voice_installed / 'tools/omnivoice-cpu-setup/omnivoice-cpu-runtime.json'
    if changed == 'manifest':
        target.write_bytes(b'An edited runtime is not a setup authority.')
    elif changed == 'unlisted':
        target.with_name('unlisted.py').write_bytes(b'Unlisted code; never execute.')
    else:
        (tmp_path / 'linked-cpu-manifest').hardlink_to(target)
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_cpu_voice_setup(opened)
    assert str(error.value) == setup.CPU_VOICE_NOT_VERIFIED
    opened.assert_not_called()


def test_cpu_voice_handoff_refuses_maintenance_and_native_open_failure(cpu_voice_installed):
    managed(cpu_voice_installed)
    opened = Mock(return_value=True)
    with installation_lease(cpu_voice_installed.parent, exclusive=True):
        with pytest.raises(setup.SetupUnavailable) as error:
            setup.open_cpu_voice_setup(opened)
    assert str(error.value) == setup.CPU_VOICE_NOT_VERIFIED
    opened.assert_not_called()
    opened.return_value = False
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_cpu_voice_setup(opened)
    assert str(error.value) == setup.CPU_VOICE_NOT_OPENED
    opened.assert_called_once_with(str(cpu_voice_installed / 'SetupCpuVoice.cmd'))


RESEARCH_FILES = (
    'SetupLocalResearchModel.cmd', 'StartLocalResearchModel.cmd',
    'tools/research-model-setup/setup_local_research_model.py',
    'tools/research-model-setup/source-lock.json',
    'tools/research-model-setup/LLAMA_LICENSE.txt',
    'tools/research-model-setup/LLVM_LICENSE.txt',
    'tools/research-model-setup/QWEN3_LICENSE.txt',
    'tools/research-model-setup/QWEN3_MODEL_CARD.md',
    'tools/research-model-setup/QUANT_MODEL_CARD.md',
)


@pytest.fixture
def research_model_installed(installed):
    manifest_path = installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    for name in RESEARCH_FILES:
        path = installed / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = ('Synthetic unexecuted research setup asset: ' + name).encode('utf-8')
        path.write_bytes(raw)
        manifest['files'][name] = sha256(raw).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    return installed


@pytest.mark.parametrize('action,launcher', [
    (setup.open_local_research_model_setup, 'SetupLocalResearchModel.cmd'),
    (setup.open_local_research_model_start, 'StartLocalResearchModel.cmd'),
])
def test_research_handoff_holds_the_actual_installation_lease(research_model_installed, action, launcher):
    managed(research_model_installed)
    before = {path: path.read_bytes() for path in research_model_installed.rglob('*') if path.is_file()}
    calls = []
    def open_native(path):
        assert path == str(research_model_installed / launcher)
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with installation_lease(research_model_installed.parent, exclusive=True):
                pytest.fail('A maintenance writer overlapped the research model handoff.')
        calls.append(path)
        return True
    assert action(open_native) == research_model_installed / launcher
    assert calls == [str(research_model_installed / launcher)]
    assert {path: path.read_bytes() for path in before} == before
    with installation_lease(research_model_installed.parent, exclusive=True):
        pass


@pytest.mark.parametrize('missing', RESEARCH_FILES)
def test_research_handoff_requires_the_whole_shipped_closure(research_model_installed, missing):
    manifest_path = research_model_installed / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    del manifest['files'][missing]
    (research_model_installed / missing).unlink()
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    opened = Mock(return_value=True)
    for action in (setup.open_local_research_model_setup, setup.open_local_research_model_start):
        with pytest.raises(setup.SetupUnavailable) as error:
            action(opened)
        assert str(error.value) == setup.RESEARCH_NOT_INSTALLED
    opened.assert_not_called()


@pytest.mark.parametrize('changed', [
    'StartLocalResearchModel.cmd',
    'tools/research-model-setup/source-lock.json',
    'tools/research-model-setup/QUANT_MODEL_CARD.md',
    'tools/research-model-setup/unlisted.py',
])
def test_research_handoff_rejects_changed_or_extra_files(research_model_installed, changed):
    (research_model_installed / changed).write_bytes(b'Changed or unlisted; must not execute.')
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_local_research_model_start(opened)
    assert str(error.value) == setup.RESEARCH_NOT_VERIFIED
    opened.assert_not_called()


def test_research_handoff_refuses_maintenance_and_rejected_native_open(research_model_installed):
    managed(research_model_installed)
    opened = Mock(return_value=False)
    with installation_lease(research_model_installed.parent, exclusive=True):
        with pytest.raises(setup.SetupUnavailable) as error:
            setup.open_local_research_model_setup(opened)
    assert str(error.value) == setup.RESEARCH_NOT_VERIFIED
    opened.assert_not_called()
    with pytest.raises(setup.SetupUnavailable) as error:
        setup.open_local_research_model_start(opened)
    assert str(error.value) == setup.RESEARCH_NOT_OPENED
    opened.assert_called_once_with(str(research_model_installed / 'StartLocalResearchModel.cmd'))
