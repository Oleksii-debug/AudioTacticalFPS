"""Native-boundary fixtures over real CPU voice registration; no wx/native inference claim."""
from collections import deque
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.runtime_settings import EngineProfileStore
from carr_library.ui import audio_studio
from carr_library.ui import kx47_omnivoice_dialog as ui
from tests.audio.test_omnivoice_cpu_profile import prepared, REFERENCE


def view(prepared, tmp_path, monkeypatch, *, locale='en'):
    p = prepared
    target_parent = tmp_path / 'voice-revisions'
    target_parent.mkdir()
    state = SimpleNamespace(
        parent=target_parent, directories=deque(), picker_result=1, consent=2,
        choice=0, jobs=[], events=[], pickers=[], result=None,
        values={'name': 'Голос UI {A} &', 'folder': 'from-ui',
                'transcript': REFERENCE, 'languages': 'uk, en', 'device': 'CPU'})
    studio = SimpleNamespace(
        parent=SimpleNamespace(ui_language=locale), dialog=object(),
        controller=audio_studio.StudioController(private_root=p.library),
        busy=False, closed=False, cancelled=Event(),
        _message=lambda text, **kw: state.events.append(('message', text, kw)),
        _error=lambda error: pytest.fail(str(error)))

    def run(label, work, done):
        state.jobs.append((label, work, done))
        studio.busy = True
        return True

    studio._run = run

    def picker(kind, title, path, result, options):
        state.events.append((kind, title, options))
        instance = SimpleNamespace(ShowModal=lambda: result, GetPath=lambda: str(path), Destroy=Mock())
        state.pickers.append(instance)
        return instance

    def directory(parent, title, **options):
        return picker('directory', title, state.directories.popleft(),
                      state.picker_result, options)

    def recording(parent, title, **options):
        return picker('recording', title, p.wav, state.picker_result, options)

    def question(parent, message, title, style):
        return picker('permission', title, '', state.consent, {'message': message, 'style': style})

    studio.wx = SimpleNamespace(
        DirDialog=directory, FileDialog=recording, MessageDialog=question,
        ID_OK=1, ID_YES=2, DD_DIR_MUST_EXIST=4, FD_OPEN=8,
        FD_FILE_MUST_EXIST=16, YES_NO=32, NO_DEFAULT=64, ICON_QUESTION=128, FD_MULTIPLE=256)

    def fields(parent, title, values, explanation=''):
        state.events.append(('fields', title, values, explanation))
        return state.values

    def choose(parent, title, label, choices):
        state.events.append(('languages', title, label, choices))
        return state.choice

    monkeypatch.setattr(ui, 'NativeDialogs', lambda: SimpleNamespace(fields=fields, choose=choose))
    monkeypatch.setattr(omni, '_run',
        lambda *args, **kwargs: pytest.fail('Enrollment must never launch speech synthesis.'))

    def finish():
        _, work, done = state.jobs[-1]
        try:
            state.result = work()
        finally:
            studio.busy = False
        done(state.result)
        return state.result

    return studio, state, finish


@pytest.mark.parametrize('locale', ['en', 'uk'])
def test_cpu_enrollment_uses_native_choices_and_the_real_deferred_profile_registry(prepared, tmp_path, monkeypatch, locale):
    studio, state, finish = view(prepared, tmp_path, monkeypatch, locale=locale)
    state.directories.extend((prepared.root, state.parent))
    calls_before = len(prepared.state['calls'])
    assert ui.show_cpu_omnivoice(studio) is True
    destination = state.parent / 'from-ui'
    assert len(state.jobs) == 1 and studio.busy and not destination.exists()
    assert len(prepared.state['calls']) == calls_before
    fields = next(event for event in state.events if event[0] == 'fields')
    assert [item[0] for item in fields[2]] == ['name', 'folder', 'transcript']
    assert fields[1] == ('Створити багатомовний голос на CPU' if locale == 'uk'
                         else 'Create a multilingual CPU voice')
    languages = next(event for event in state.events if event[0] == 'languages')
    assert languages[3][:3] == (['Українська й англійська', 'Українська', 'Англійська']
                                if locale == 'uk' else ['Ukrainian and English', 'Ukrainian', 'English'])
    question = next(event for event in state.events if event[0] == 'permission')
    assert question[2]['style'] & studio.wx.NO_DEFAULT
    state.values['name'] = 'changed after submission'
    state.values['transcript'] = 'changed after submission'
    registered = finish()
    manifest = LocalModelManifest.load(destination / 'manifest.json', engine=omni.ENGINE)
    assert manifest.model_id == 'Голос UI {A} &'
    assert manifest.settings['profile_format'] == 3
    assert manifest.settings['runtime_profile'] == cpu.PROFILE_ID
    assert manifest.settings['runtime_manifest_sha256'] == prepared.checksum
    assert manifest.settings['languages'] == ['uk', 'en']
    assert manifest.settings['device'] == 'CPU'
    assert (destination / 'sample.txt').read_text(encoding='utf-8') == REFERENCE
    assert EngineProfileStore(prepared.library).review(registered.id).manifest.path == manifest.path
    message = next(event for event in state.events if event[0] == 'message')
    assert 'Голос UI {A} &' in message[1] and message[2] == {'focus': True}
    assert ('зареєстровано' if locale == 'uk' else 'registered') in message[1]
    assert prepared.state['held'] == 0
    for picker in state.pickers:
        picker.Destroy.assert_called_once()


@pytest.mark.parametrize('choice,expected', [(1, ['uk']), (2, ['en']), (3, ['en'])])
def test_selected_output_languages_remain_explicit_and_independent_of_interface(prepared, tmp_path, monkeypatch, choice, expected):
    studio, state, finish = view(prepared, tmp_path, monkeypatch, locale='uk')
    state.choice, state.values['languages'] = choice, 'en'
    state.directories.extend((prepared.root, state.parent))
    ui.show_cpu_omnivoice(studio)
    requested = next(event for event in state.events if event[0] == 'fields')[2]
    assert ('languages' in {field[0] for field in requested}) is (choice == 3)
    finish()
    manifest = LocalModelManifest.load(state.parent / 'from-ui/manifest.json', engine=omni.ENGINE)
    assert manifest.settings['languages'] == expected


@pytest.mark.parametrize('stop', ['folder', 'languages', 'permission'])
def test_declined_native_steps_create_no_job_or_private_profile(prepared, tmp_path, monkeypatch, stop):
    studio, state, finish = view(prepared, tmp_path, monkeypatch)
    state.directories.extend((prepared.root, state.parent))
    if stop == 'folder':
        state.picker_result = 0
    elif stop == 'languages':
        state.choice = None
    else:
        state.consent = 0
    before = len(prepared.state['calls'])
    assert ui.show_cpu_omnivoice(studio) is None
    assert state.jobs == [] and not (state.parent / 'from-ui').exists()
    assert len(prepared.state['calls']) == before
    assert not any(event[0] == 'message' for event in state.events)
    for picker in state.pickers:
        picker.Destroy.assert_called_once()


def test_stopping_before_worker_admission_creates_no_profile(prepared, tmp_path, monkeypatch):
    studio, state, finish = view(prepared, tmp_path, monkeypatch)
    state.directories.extend((prepared.root, state.parent))
    ui.show_cpu_omnivoice(studio)
    studio.cancelled.set()
    with pytest.raises(InterruptedError):
        finish()
    assert not (state.parent / 'from-ui').exists() and prepared.state['held'] == 0
    assert not any(event[0] == 'message' for event in state.events)


def test_an_unqualified_package_cannot_be_registered_through_the_dialog(prepared, tmp_path, monkeypatch):
    studio, state, finish = view(prepared, tmp_path, monkeypatch)
    state.directories.extend((prepared.root, state.parent))
    monkeypatch.setattr(cpu, 'QUALIFIED_MANIFESTS', frozenset())
    ui.show_cpu_omnivoice(studio)
    with pytest.raises(ModelManifestError, match='qualified'):
        finish()
    assert not (state.parent / 'from-ui').exists()
    assert not list(state.parent.glob('.omnivoice-profile-*'))
    assert not any(event[0] == 'message' for event in state.events)


def test_voice_profile_cannot_be_published_inside_the_library(prepared, tmp_path, monkeypatch):
    studio, state, finish = view(prepared, tmp_path, monkeypatch)
    state.directories.extend((prepared.root, prepared.library))
    with pytest.raises(ValueError, match='separate'):
        ui.show_cpu_omnivoice(studio)
    assert not state.jobs and not (prepared.library / 'from-ui').exists()
    assert not any(event[0] == 'permission' for event in state.events)


@pytest.mark.parametrize('state_name', ['busy', 'closed'])
def test_a_busy_or_closed_studio_does_not_open_another_enrollment(prepared, tmp_path, monkeypatch, state_name):
    studio, state, finish = view(prepared, tmp_path, monkeypatch)
    setattr(studio, state_name, True)
    ui.show_cpu_omnivoice(studio)
    ui.show_omnivoice(studio, prepared.root, prepared.wav)
    assert state.events == [] and state.jobs == []


@pytest.mark.parametrize('selected', [4, 5])
def test_studio_routes_cpu_and_legacy_enrollment_without_implicit_fallback(prepared, tmp_path, monkeypatch, selected):
    from carr_library.ui import speech_preparation

    studio, state, finish = view(prepared, tmp_path, monkeypatch)
    mode = SimpleNamespace(ShowModal=lambda: studio.wx.ID_OK,
                           GetSelection=lambda: selected, Destroy=Mock())
    studio.wx.SingleChoiceDialog = lambda *args, **kwargs: mode
    roots, legacy, current = [], [], []
    def old_installation(*args):
        roots.append(True)
        return prepared.root
    monkeypatch.setattr(speech_preparation, 'choose_kx47_installation', old_installation)
    monkeypatch.setattr(ui, 'show_omnivoice', lambda *args: legacy.append(args))
    monkeypatch.setattr(ui, 'show_cpu_omnivoice', lambda *args: current.append(args))
    audio_studio.AudioStudioDialog.kx47_voice(studio)
    mode.Destroy.assert_called_once()
    assert roots == ([True] if selected == 4 else [])
    assert legacy == ([(studio, prepared.root, prepared.wav)] if selected == 4 else [])
    assert current == ([(studio,)] if selected == 5 else [])


def test_a_replaced_selected_parent_is_refused_before_profile_publication(prepared, tmp_path, monkeypatch):
    studio, state, finish = view(prepared, tmp_path, monkeypatch)
    state.directories.extend((prepared.root, state.parent))
    ui.show_cpu_omnivoice(studio)
    original = state.parent.with_name('selected-original')
    state.parent.rename(original)
    state.parent.mkdir()
    with pytest.raises(ValueError, match='folder changed'):
        finish()
    assert not (state.parent / 'from-ui').exists() and not (original / 'from-ui').exists()
    assert not any(event[0] == 'message' for event in state.events)
