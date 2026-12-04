"""Controller admission and MP3 preview; peers controlled, no native dialog."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.ui import audio_studio as studio


@pytest.fixture
def setup(tmp_path, monkeypatch):
    controller = object.__new__(studio.StudioController)
    controller.private_root = tmp_path / 'private'
    controller.project_path = None
    controller.project_id = 'a' * 32
    controller.loading_budget = 4096
    controller.output_dir = None
    controller._file_hash = None
    controller._saved_value = 'previous'
    state = SimpleNamespace(stopped=False, calls=[], trigger=None)

    def called(name):
        state.calls.append(name)
        if state.trigger == name:
            state.stopped = True

    def digest(path, *, budget):
        called('digest')
        return sha256(path.read_bytes()).hexdigest()

    def document():
        called('document')
        return {'output_dir': None, 'title': 'edited'}

    def serialize(value):
        called('serialize')
        return '{"output_dir": null, "title": "edited"}\n'

    def publish(path, value, expected, **kwargs):
        called('publish')
        path.write_bytes(value.encode('utf-8'))

    class Managed:
        def __init__(self, root):
            called('managed')

        def locate(self, selected, project_id):
            called('locate')
            return None

    monkeypatch.setattr(studio, '_path_digest', digest)
    monkeypatch.setattr(studio, '_json_text', serialize)
    monkeypatch.setattr(studio, 'ManagedProjects', Managed)
    monkeypatch.setattr(controller, '_protect_original', lambda path: called('protect'))
    monkeypatch.setattr(controller, 'to_dict', document)
    monkeypatch.setattr(controller, '_write_checked', publish)
    return controller, state


def test_unapproved_existing_destination_not_read(setup, tmp_path):
    controller, state = setup
    path = tmp_path / 'other.json'
    path.write_bytes(b'other document')
    with pytest.raises(FileExistsError, match='confirm replacement'):
        controller.save(path)
    assert 'digest' not in state.calls and 'publish' not in state.calls
    assert path.read_bytes() == b'other document'
    assert controller.project_path is None


@pytest.mark.parametrize('trigger', ['entry', 'protect', 'digest', 'managed', 'locate', 'document', 'serialize'])
def test_cancelled_before_publication_preserves_state(setup, tmp_path, trigger):
    controller, state = setup
    path = tmp_path / 'project.json'
    path.write_bytes(b'previous')
    controller.project_path = path
    controller._file_hash = sha256(b'previous').hexdigest()
    state.trigger = trigger
    state.stopped = trigger == 'entry'
    before = (controller.project_path, controller._file_hash, controller._saved_value, controller.output_dir)
    with pytest.raises(TimeoutError):
        controller.save(cancelled=lambda: state.stopped)
    assert 'publish' not in state.calls
    assert path.read_bytes() == b'previous'
    assert (controller.project_path, controller._file_hash, controller._saved_value, controller.output_dir) == before
    if trigger == 'entry':
        assert state.calls == []


def test_successful_save_updates_state_once(setup, tmp_path):
    controller, state = setup
    path = tmp_path / 'project.json'
    assert controller.save(path) == path
    assert state.calls.count('publish') == 1
    assert controller._file_hash == sha256(path.read_bytes()).hexdigest()
    assert controller.project_path == path

 
@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_successful_real_publication_keeps_exact_utf8_hash_on_resave(setup, tmp_path, monkeypatch, newline):
    controller, _ = setup
    controller.private_root.mkdir()
    monkeypatch.setattr(controller, '_write_checked',
                        studio.StudioController._write_checked.__get__(controller))
    path = tmp_path / 'Сцена.json'
    for title in ('Перший', 'Другий'):
        payload = '{"output_dir": null, "title": "' + title + '"}' + newline
        monkeypatch.setattr(studio, '_json_text', lambda value: payload)
        assert controller.save(path) == path
        assert path.read_bytes() == payload.encode('utf-8')
        assert controller._file_hash == sha256(path.read_bytes()).hexdigest()
        assert controller._saved_value == payload
        assert controller.project_path == path


@pytest.mark.parametrize('rate', [8000, 48000, 96000])
def test_mp3_preview_distinguishes_interchange_and_master(rate):
    plan = SimpleNamespace(to_dict=lambda: {'output_format': 'mp3', 'sample_rate': rate})
    description = studio.plan_description(plan)
    assert 'compressed listening copy' in description
    assert 'decoded frame count' in description
    assert 'master.wav and WAV stems' in description


def test_wav_preview_has_no_mp3_warning():
    plan = SimpleNamespace(to_dict=lambda: {'output_format': 'wav', 'sample_rate': 48000})
    assert 'MP3 is a compressed listening copy' not in studio.plan_description(plan)
