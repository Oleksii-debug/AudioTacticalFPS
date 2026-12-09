import pytest
from carr_library.assistant import models, validation


NONLOCAL = [prefix + tail for prefix in ('//', '\\\\', '/\\', '\\/')
            for tail in ('example.invalid/share/voice.wav', '?/C:/voice.wav')]


@pytest.mark.parametrize('value', NONLOCAL)
def test_live_rejects_nonlocal_before_path_construction(monkeypatch, value):
    def forbidden(*args, **kwargs):
        pytest.fail('A forbidden spelling reached path construction.')
    monkeypatch.setattr(models, 'Path', forbidden)
    with pytest.raises(ValueError, match='local filesystem path'):
        models.local_path(value, must_exist=False)


@pytest.mark.parametrize('value', NONLOCAL)
def test_saved_rejects_nonlocal(value):
    with pytest.raises(ValueError, match='absolute local paths'):
        validation._path(value)


def test_normalized_nonlocal_rejected_before_probe(monkeypatch):
    class Normalized:
        def expanduser(self):
            return self
        def absolute(self):
            return self
        def __str__(self):
            return '//example.invalid/share/voice.wav'
        @property
        def parents(self):
            pytest.fail('A forbidden expanded path reached filesystem probing.')
    monkeypatch.setattr(models, 'Path', lambda value: Normalized())
    with pytest.raises(ValueError, match='local filesystem path'):
        models.local_path('relative.wav', must_exist=False)


@pytest.mark.parametrize('value', ['/private/voice.wav', 'C:/private/voice.wav',
                                  'C:\\private\\voice.wav'])
def test_saved_local_control(value):
    assert validation._path(value).is_absolute()


def test_live_local_control(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / 'voice.wav'
    source.write_bytes(b'local synthetic fixture')
    assert models.local_path('voice.wav') == source.resolve()
    assert models.local_path(source) == source.resolve()
