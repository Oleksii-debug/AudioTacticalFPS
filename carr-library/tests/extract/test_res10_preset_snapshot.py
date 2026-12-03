"""OCR preset snapshot admission; use the existing bounded JSON reader."""
import json
import os

import pytest

from carr_library.audio import jobs
from carr_library.extract import ocr_languages as models


def payload(name='Українська і slovenčina'):
    row = dict(name=name, languages='ukr+slk+eng', orientation=False, model_policy='default')
    return json.dumps(dict(version=1, presets=[row]), ensure_ascii=False).encode(), row


def test_missing_and_unicode_presets(tmp_path):
    root = tmp_path / 'Бібліотека Ľ'
    root.mkdir()
    assert models.load_presets(root) == ()
    data, row = payload()
    path = root / models.FILENAME
    path.write_bytes(data)
    assert models.load_presets(root) == (row,)
    assert path.read_bytes() == data


@pytest.mark.parametrize('kind', ['symlink', 'hardlink', 'dangling'])
def test_link_substitution_after_namespace_check(tmp_path, monkeypatch, kind):
    path = tmp_path / models.FILENAME
    path.write_bytes(payload()[0])
    other = tmp_path / 'other-library.json'
    foreign = payload('Other library')[0]
    if kind != 'dangling':
        other.write_bytes(foreign)
    original = models._preset_path

    def substitute(root):
        result = original(root)
        path.unlink()
        try:
            if kind == 'hardlink':
                os.link(other, path)
            else:
                path.symlink_to(other)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f'Local filesystem does not permit {kind}: {exc}')
        return result

    monkeypatch.setattr(models, '_preset_path', substitute)
    with pytest.raises(models.OcrLanguageError, match='read safely'):
        models.load_presets(tmp_path)
    if kind != 'dangling':
        assert other.read_bytes() == foreign


def test_oversized_and_duplicate_field_remain_rejected(tmp_path):
    path = tmp_path / models.FILENAME
    path.write_bytes(b' ' * (models.MAX_PRESET_BYTES + 1))
    with pytest.raises(models.OcrLanguageError, match='too large'):
        models.load_presets(tmp_path)
    path.write_bytes(b'{"version":1,"version":1,"presets":[]}')
    with pytest.raises(models.OcrLanguageError, match='repeated field'):
        models.load_presets(tmp_path)


def test_read_rejects_in_place_change(tmp_path, monkeypatch):
    path = tmp_path / models.FILENAME
    initial, _ = payload('First')
    changed, _ = payload('Other')
    assert len(initial) == len(changed)
    path.write_bytes(initial)
    original = jobs._open_json_file

    class MutatingStream:
        def __init__(self, stream):
            self.stream = stream
        def fileno(self):
            return self.stream.fileno()
        def close(self):
            self.stream.close()
        def read(self, size):
            result = self.stream.read(size)
            path.write_bytes(changed)
            stamp = path.stat().st_mtime_ns
            os.utime(path, ns=(stamp, stamp + 1_000_000_000))
            return result

    def mutate(name):
        return MutatingStream(original(name))

    monkeypatch.setattr(jobs, '_open_json_file', mutate)
    with pytest.raises(models.OcrLanguageError, match='read safely'):
        models.load_presets(tmp_path)
    assert path.read_bytes() == changed


def test_atomic_replace_keeps_one_complete_snapshot(tmp_path, monkeypatch):
    path = tmp_path / models.FILENAME
    initial, first = payload('First')
    changed, second = payload('Other')
    path.write_bytes(initial)
    staged = tmp_path / 'new.json'
    staged.write_bytes(changed)
    original = jobs._open_json_file
    readers, publication = [], []

    class PublishingStream:
        def __init__(self, stream):
            self.stream = stream
        def fileno(self):
            return self.stream.fileno()
        def close(self):
            self.stream.close()
        def read(self, size):
            result = self.stream.read(size)
            assert not self.stream.closed
            if os.name == 'nt':
                # Observe the real Windows open-reader boundary. The old complete
                # snapshot stays valid; publication waits for that reader to close.
                with pytest.raises(PermissionError) as denied:
                    os.replace(staged, path)
                assert denied.value.winerror in (5, 32)
                assert path.read_bytes() == initial
                assert staged.read_bytes() == changed
                publication.append('native-replacement-denied')
            else:
                os.replace(staged, path)
                assert path.read_bytes() == changed
                publication.append('replaced-while-reader-held')
            return result

    def publish(name):
        stream = original(name)
        readers.append(stream)
        return PublishingStream(stream)

    with monkeypatch.context() as patch:
        patch.setattr(jobs, '_open_json_file', publish)
        assert models.load_presets(tmp_path) == (first,)
    assert len(readers) == 1 and readers[0].closed
    if os.name == 'nt':
        assert publication == ['native-replacement-denied']
        os.replace(staged, path)
    else:
        assert publication == ['replaced-while-reader-held']
    assert not staged.exists()
    assert models.load_presets(tmp_path) == (second,)
    assert path.read_bytes() == changed
