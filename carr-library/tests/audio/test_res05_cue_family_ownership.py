"""One WAV stem must not carry a different generator's unfinished receipts."""
from pathlib import Path

import pytest
from filelock import FileLock, Timeout
from carr_library.audio import music


@pytest.fixture
def dispatch(monkeypatch):
    calls = []

    def called(family):
        def render(target, **kwargs):
            target = Path(target)
            # Admission and dispatch must occur under the common stem lock.
            with pytest.raises(Timeout):
                FileLock(target.with_name(target.stem + '.wav.music.lock')).acquire(timeout=0)
            calls.append(family)
            return family
        return render

    monkeypatch.setattr(music, '_render_music', called('music'))
    monkeypatch.setattr(music, '_render_sound_cue_bound', called('sound'))
    return calls


def invoke(family, target):
    if family == 'music':
        return music.render_music(target, duration=1, ffmpeg='unused')
    return music.render_sound_cue(target, cue='click', duration=1, seed=0, ffmpeg='unused')


@pytest.mark.parametrize('family,suffix', (
    ('music', '.sfx.json'), ('sound', '.music.json'),
    ('sound', '.mid'), ('sound', '.music-work'),
))
@pytest.mark.parametrize('extension', ('.wav', '.WAV'))
@pytest.mark.parametrize('kind', ('file', 'directory', 'dangling-link'))
def test_other_family_marker_is_never_adopted(tmp_path, dispatch, family, suffix, extension, kind):
    target = tmp_path / ('test' + extension)
    marker = tmp_path / ('test' + suffix)
    if kind == 'directory':
        marker.mkdir()
        (marker / 'state.json').write_bytes(b'owned elsewhere')
    elif kind == 'dangling-link':
        try:
            marker.symlink_to(tmp_path / 'not-present')
        except (OSError, NotImplementedError):
            pytest.skip('Creating a symlink is unavailable on this test host.')
    else:
        marker.write_bytes(b'owned elsewhere')
    identity = marker.lstat()
    with pytest.raises(FileExistsError):
        invoke(family, target)
    assert not dispatch
    assert not target.exists()
    assert marker.lstat().st_ino == identity.st_ino
    if kind == 'file':
        assert marker.read_bytes() == b'owned elsewhere'
    elif kind == 'directory':
        assert (marker / 'state.json').read_bytes() == b'owned elsewhere'
    else:
        assert marker.is_symlink()


@pytest.mark.parametrize('family,suffix', (
    ('sound', '.sfx.json'), ('music', '.music.json'),
    ('music', '.mid'), ('music', '.music-work'),
))
@pytest.mark.parametrize('extension', ('.wav', '.WAV'))
def test_own_family_marker_remains_for_existing_resume_validation(tmp_path, dispatch, family, suffix, extension):
    (tmp_path / ('test' + suffix)).write_bytes(b'leave validation to renderer')
    assert invoke(family, tmp_path / ('test' + extension)) == family
    assert dispatch == [family]


@pytest.mark.parametrize('family', ('music', 'sound'))
def test_other_stem_is_independent(tmp_path, dispatch, family):
    for suffix in ('.sfx.json', '.music.json', '.mid', '.music-work'):
        (tmp_path / ('other' + suffix)).write_bytes(b'other stem')
    assert invoke(family, tmp_path / 'test.wav') == family
    assert dispatch == [family]
