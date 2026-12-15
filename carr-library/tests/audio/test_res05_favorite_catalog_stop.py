"""Stop settlement for the ordinary saved Studio audio library.

Synthetic local WAV only. No model or physical playback claims.
"""
from pathlib import Path
import struct
from threading import Event
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import managed
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.managed import ManagedProjects
from carr_library.ui.audio_studio import StudioController


def _studio(root, title):
    studio = StudioController(private_root=root)
    studio.new('[duration 1]\n', title=title, input_kind='script')
    studio.save_in_library()
    return studio


def _perform(studio, request):
    editor = studio.clip_editor(studio.clip_snapshot())
    result = studio.prepare_clip_edit(editor, request)
    studio.accept_clip_edit(result)
    return result


def test_favorite_empty_catalog_observes_stop_at_enumeration_eof(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'Бібліотека')
    base = app.root / 'audio-projects'
    base.mkdir(exist_ok=True)
    service = ManagedProjects(app.root)
    stop = Event()
    original = Path.iterdir

    def iterdir(path):
        yield from original(path)
        if path == base:
            stop.set()

    with monkeypatch.context() as scoped:
        scoped.setattr(Path, 'iterdir', iterdir)
        with pytest.raises(RenderCancelled):
            service.audio_favorites(cancelled=stop.is_set)
    assert service.audio_favorites() == ()
    assert list(base.iterdir()) == []


def test_favorite_catalog_stops_before_reading_second_project(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'Бібліотека')
    studios = [_studio(app.root, 'Мотив'), _studio(app.root, 'Другий')]
    service = ManagedProjects(app.root)
    paths = sorted(studio.project_path for studio in studios)
    original_bytes = {path: path.read_bytes() for path in paths}
    stop, reads = Event(), []
    original = managed.read_document

    def read(path, **kwargs):
        data = original(path, **kwargs)
        reads.append(path)
        stop.set()
        return data

    with monkeypatch.context() as scoped:
        scoped.setattr(managed, 'read_document', read)
        with pytest.raises(RenderCancelled):
            service.audio_favorites(cancelled=stop.is_set)
    assert reads == paths[:1]
    assert service.audio_favorites() == ()
    assert {path: path.read_bytes() for path in paths} == original_bytes
    assert {path for _, path in service.projects()} == set(paths)


def test_favorite_resolution_stops_after_final_directory_review(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'Бібліотека')
    studio = _studio(app.root, 'Музика')
    source = tmp_path / 'Мотив.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<h', 1000) * 8000)
    added = _perform(studio, {'action': 'add', 'scene_id': 'scene-000001',
        'source': source, 'values': {'start': 0, 'duration': .5, 'track': 'music',
                                     'title': 'Theme'}})
    _perform(studio, {'action': 'favorite', 'scene_id': 'scene-000001',
        'clip_id': added['clip_id'], 'fields': {'name': 'Мотив', 'rights': 'Test PCM',
                                               'provenance': 'Synthetic', 'recipe_path': ''}})
    studio.save()
    service = ManagedProjects(app.root)
    selected, = service.audio_favorites()
    original = managed.checked_directory
    path, value = service.resolve_audio_favorite(selected)
    before = studio.project_path.read_bytes(), path.read_bytes(), source.read_bytes()
    stop = Event()

    def checked(directory, **kwargs):
        result = original(directory, **kwargs)
        if directory == path.parent:
            stop.set()
        return result

    with monkeypatch.context() as scoped:
        scoped.setattr(managed, 'checked_directory', checked)
        with pytest.raises(RenderCancelled):
            service.resolve_audio_favorite(selected, cancelled=stop.is_set)
    assert stop.is_set()
    assert service.resolve_audio_favorite(selected) == (path, value)
    assert (studio.project_path.read_bytes(), path.read_bytes(), source.read_bytes()) == before
    assert StudioController(private_root=app.root).open(studio.project_path).asset_favorites == [value]
