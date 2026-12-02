"""Stop and library identity at the media export publication boundary.

Uses real directories and files, controlled service/receipt/publication peers.
Does not exercise FFmpeg, native file locking, or native GUI.
"""
from contextlib import contextmanager
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest
from carr_library.audio import media_conversion as media


@pytest.mark.parametrize('point', ['entry', 'parent', 'lock', 'inventory', 'stage',
                                   'last_hash', 'manifest', 'parent_recheck',
                                   'library_changed', 'after_publish', None])
def test_export_stop_boundaries(tmp_path, monkeypatch, point):
    root = tmp_path / 'library'
    job = root / 'media' / 'job'
    source = job / 'results' / '000001' / 'аудіо.wav'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'PCM test payload')
    dest = tmp_path / 'export'
    row = {'index': 1}
    receipt = {'output': {'path': source.name}}
    definition = {'inputs': [row]}
    stopped = point == 'entry'
    events = []

    def hit(name):
        nonlocal stopped
        events.append(name)
        if point == name:
            stopped = True

    def current():
        hit('current')
        if point == 'library_changed' and 'manifest' in events:
            raise ValueError('The selected media library has changed; reopen the tool.')

    def get_job(_):
        hit('job')
        return job

    service = SimpleNamespace(library_root=root, _job=get_job, _current=current)
    monkeypatch.setattr(media, 'local_path', Path)
    monkeypatch.setattr(media, 'checked_directory', lambda p: p)
    monkeypatch.setattr(media, 'optional_present', Path.exists)
    def regular(p, **kwargs):
        hit('parent_recheck' if 'parent' in events else 'parent')
        return p.stat()
    monkeypatch.setattr(media, 'regular', regular)
    @contextmanager
    def lock(_):
        hit('lock')
        yield
    monkeypatch.setattr(media, 'project_lock', lock)
    monkeypatch.setattr(media, 'read_definition', lambda _: definition)
    def inventory(*args, **kwargs):
        hit('inventory')
        return (receipt,)
    monkeypatch.setattr(media, 'verified_results', inventory)
    monkeypatch.setattr(media, 'output_name', lambda _: source.name)
    original_mkdtemp = media.tempfile.mkdtemp
    def stage(*args, **kwargs):
        path = original_mkdtemp(*args, **kwargs)
        hit('stage')
        return path
    monkeypatch.setattr(media.tempfile, 'mkdtemp', stage)
    def copy(src, target, **kwargs):
        hit('copy')
        shutil.copyfile(src, target)
    monkeypatch.setattr(media, 'publish_new', copy)
    def hash_output(*args, **kwargs):
        hit('last_hash')
    monkeypatch.setattr(media, '_hash', hash_output)
    monkeypatch.setattr(media, 'digest', lambda _: 'digest')
    def manifest(path, _):
        hit('manifest')
        path.write_text('{}')
    monkeypatch.setattr(media, 'atomic_json', manifest)
    def publish(stage, target, *, cancelled):
        media.media_worker.check(cancelled)
        hit('publish')
        stage.rename(target)
        hit('after_publish')
    monkeypatch.setattr(media, 'publish_noreplace', publish)
    action = lambda: media.MediaConversionService.export(service, 'job', dest, cancelled=lambda: stopped)
    if point in (None, 'after_publish'):
        assert action() == dest
        assert (dest / source.name).read_bytes() == source.read_bytes()
        assert 'publish' in events
    elif point == 'library_changed':
        with pytest.raises(ValueError, match='library has changed'):
            action()
        assert not dest.exists()
        assert 'publish' not in events
    else:
        with pytest.raises(InterruptedError):
            action()
        assert not dest.exists()
        forbidden = {'entry': 'job', 'parent': 'lock', 'lock': 'inventory',
                     'inventory': 'stage', 'stage': 'copy', 'last_hash': 'manifest',
                     'manifest': 'parent_recheck', 'parent_recheck': 'publish'}
        assert forbidden[point] not in events
    assert source.read_bytes() == b'PCM test payload'
    assert not list(tmp_path.glob('.media-export-*'))
