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
@pytest.mark.parametrize('count', [1, 3])
def test_export_stop_boundaries(tmp_path, monkeypatch, point, count):
    root = tmp_path / 'library'
    job = root / 'media' / 'job'
    sources, rows, receipts = [], [], []
    for i in range(1, count + 1):
        source = job / 'results' / f'{i:06d}' / f'аудіо-{i}.wav'
        source.parent.mkdir(parents=True)
        source.write_bytes(b'PCM test payload' + bytes([i]))
        sources.append((source, source.read_bytes()))
        rows.append({'index': i})
        receipts.append({'output': {'path': source.name}})
    dest = tmp_path / 'export'
    definition = {'inputs': rows}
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
    monkeypatch.setattr(media, 'local_path', lambda p, **kwargs: Path(p))
    monkeypatch.setattr(media, 'checked_directory', lambda p: p)
    monkeypatch.setattr(media, 'optional_present', Path.exists)
    def regular(p, **kwargs):
        if p == tmp_path:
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
        return tuple(receipts)
    monkeypatch.setattr(media, 'verified_results', inventory)
    # A legacy output-name recomputation must not replace the checked receipt.
    monkeypatch.setattr(media, 'output_name', lambda _: 'obsolete-name.wav')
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
    def hash_output(path, *args, **kwargs):
        if path.name != 'media-export.json' and events.count('copy') == count:
            hit('last_hash')
    monkeypatch.setattr(media, '_hash', hash_output)
    monkeypatch.setattr(media, 'digest', lambda _: 'digest')
    def manifest(path, _):
        hit('manifest')
        path.write_text('{}')
    monkeypatch.setattr(media, 'atomic_json', manifest)
    def publish(stage, target, *, cancelled, expected_parent_identity=None):
        assert expected_parent_identity == (tmp_path.stat().st_dev, tmp_path.stat().st_ino)
        media.media_worker.check(cancelled)
        hit('publish')
        stage.rename(target)
        hit('after_publish')
    monkeypatch.setattr(media, 'publish_noreplace', publish)
    action = lambda: media.MediaConversionService.export(service, 'job', dest, cancelled=lambda: stopped)
    if point in (None, 'after_publish'):
        assert action() == dest
        for source, original in sources:
            assert (dest / source.name).read_bytes() == original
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
    for source, original in sources:
        assert source.read_bytes() == original
    assert not list(tmp_path.glob('.media-export-*'))
