"""Keep the selected library and the first write error across failed settings settlement."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library import preferences
from carr_library.application import LibraryApp


class _CloseFailure:
    def __init__(self, stream, error):
        self.stream, self.error = stream, error
        self.calls = 0

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self.calls += 1
        self.stream.close()
        raise self.error


@pytest.mark.parametrize('case', [
    'normal', 'ordinary_failure', 'creation_collision', 'cleanup_failure',
    'close_after_write_error', 'close_only_failure',
])
def test_library_location_write_settlement(tmp_path, monkeypatch, case):
    settings = tmp_path / 'settings.json'
    first = LibraryApp(tmp_path / 'Бібліотека А')
    second = LibraryApp(tmp_path / 'Бібліотека Б')
    wa = first.create_workspace('Retained A')
    wb = second.create_workspace('Retained B')
    first.add_text(wa, 'Source A', 'The retained first original.')
    second.add_text(wb, 'Source B', 'The retained second original.')
    preferences.remember_directory(first.root, settings)
    previous = settings.read_bytes()
    stage = tmp_path / 'settings-fixed.tmp'
    primary = OSError(28, 'Synthetic initial write failure')
    cleanup = OSError(5, 'Synthetic secondary cleanup failure')
    close = OSError(5, 'Synthetic secondary close failure')
    real_unlink, real_open = Path.unlink, Path.open
    wrappers = []

    def fail_replace(*args):
        raise primary

    def fail_unlink(path, *args, **kwargs):
        if path == stage:
            raise cleanup
        return real_unlink(path, *args, **kwargs)

    def fail_close(path, *args, **kwargs):
        stream = real_open(path, *args, **kwargs)
        if path == stage:
            wrapper = _CloseFailure(stream, close)
            wrappers.append(wrapper)
            return wrapper
        return stream

    def fail_dump(*args, **kwargs):
        raise primary

    if case == 'normal':
        preferences.remember_directory(second.root, settings)
    else:
        with monkeypatch.context() as m:
            m.setattr(preferences, 'uuid4', lambda: SimpleNamespace(hex='fixed'))
            if case in ('ordinary_failure', 'cleanup_failure'):
                m.setattr(preferences.os, 'replace', fail_replace)
            if case == 'creation_collision':
                stage.write_bytes(b'Independent temporary data')
            if case == 'cleanup_failure':
                m.setattr(Path, 'unlink', fail_unlink)
            if case in ('close_after_write_error', 'close_only_failure'):
                m.setattr(Path, 'open', fail_close)
            if case == 'close_after_write_error':
                m.setattr(json, 'dump', fail_dump)
            with pytest.raises(OSError) as raised:
                preferences.remember_directory(second.root, settings)
        assert settings.read_bytes() == previous
        assert preferences.selected_directory(settings) == first.root
        if case == 'creation_collision':
            assert isinstance(raised.value, FileExistsError)
            assert stage.read_bytes() == b'Independent temporary data'
        elif case == 'close_only_failure':
            assert raised.value is close
            assert wrappers[0].calls == 1
            assert not stage.exists()
        else:
            assert raised.value is primary
            if case == 'cleanup_failure':
                assert stage.is_file()
                assert any('Staging cleanup also failed' in note
                           for note in raised.value.__notes__)
            else:
                assert not stage.exists()
            if case == 'close_after_write_error':
                assert wrappers[0].calls == 1
                assert any('close also failed' in note
                           for note in raised.value.__notes__)
        preferences.remember_directory(second.root, settings)
        if case == 'creation_collision':
            assert stage.read_bytes() == b'Independent temporary data'
    assert preferences.selected_directory(settings) == second.root
    assert json.loads(settings.read_bytes()) == {
        'version': 1, 'active_data_dir': str(second.root)}
    assert LibraryApp(first.root).search(wa, 'retained first original')[0].verified
    assert LibraryApp(second.root).search(wb, 'retained second original')[0].verified
