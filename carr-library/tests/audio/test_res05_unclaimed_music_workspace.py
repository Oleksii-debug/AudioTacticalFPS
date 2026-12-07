"""A new score must not claim or erase reserved names in an unclaimed workspace."""
import hashlib
import os
import shutil
from pathlib import Path

import pytest
from carr_library.audio import music


@pytest.mark.parametrize('name', ['part-00000000.wav', 'part-00000000.partial.wav',
    'assembled.partial.wav', 'faded.partial.wav', 'guarded.partial.wav', 'score.partial.mid', 'provenance.partial.json'])
@pytest.mark.parametrize('kind', ['regular', 'hardlink', 'directory'])
def test_fresh_score_refuses_unclaimed_reserved_entry(tmp_path, name, kind):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is required.')
    target = tmp_path / 'музика.wav'
    work = target.with_name(target.stem + '.music-work')
    work.mkdir()
    entry = work / name
    owner = tmp_path / 'owner.bin'
    owner.write_bytes(b'independent material')
    if kind == 'regular':
        entry.write_bytes(owner.read_bytes())
    elif kind == 'hardlink':
        try:
            os.link(owner, entry)
        except OSError:
            pytest.skip('Hardlinks unavailable on this filesystem.')
    else:
        entry.mkdir()
        (entry / 'owner.bin').write_bytes(owner.read_bytes())
    before = sorted(p.name for p in work.iterdir())
    with pytest.raises(FileExistsError, match='Unclaimed music workspace'):
        music.render_music(target, duration=0.5, sample_rate=8000, tempo=240, seed=3,
                           ffmpeg=Path(binary).resolve())
    assert sorted(p.name for p in work.iterdir()) == before
    assert not (work / 'state.json').exists()
    assert not target.exists() and not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert owner.read_bytes() == b'independent material'
    if kind == 'directory':
        assert (entry / 'owner.bin').read_bytes() == owner.read_bytes()
    else:
        assert entry.read_bytes() == owner.read_bytes()
        if kind == 'hardlink':
            assert os.path.samefile(entry, owner)


@pytest.mark.parametrize('name', ['PART-00000000.WAV', 'part-99999999.wav', 'ASSEMBLED.PARTIAL.WAV'])
def test_unclaimed_reserved_namespace_is_case_insensitive_and_not_duration_dependent(tmp_path, name):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is required.')
    target = tmp_path / 'score.wav'
    work = target.with_name(target.stem + '.music-work')
    work.mkdir()
    entry = work / name
    entry.write_bytes(b'owner')
    with pytest.raises(FileExistsError, match='Unclaimed music workspace'):
        music.render_music(target, duration=0.5, sample_rate=8000, ffmpeg=Path(binary).resolve())
    assert entry.read_bytes() == b'owner'
    assert not (work / 'state.json').exists()


def test_unclaimed_unrelated_files_do_not_block_generation_or_resume(tmp_path):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is required.')
    target = tmp_path / 'score.wav'
    work = target.with_name(target.stem + '.music-work')
    work.mkdir()
    entries = [work / name for name in ('segments.txt', 'part-00000000.partial.filters', 'notes.wav')]
    for entry in entries:
        entry.write_bytes(b'owner')
    opts = dict(duration=0.5, sample_rate=8000, ffmpeg=Path(binary).resolve())
    first = music.render_music(target, **opts)
    expected = hashlib.sha256(target.read_bytes()).hexdigest()
    target.unlink()
    second = music.render_music(target, **opts)
    assert first['frames'] == second['frames'] == 4000
    assert second['provenance']['reused_chunks'] == 1
    assert hashlib.sha256(target.read_bytes()).hexdigest() == expected
    assert all(entry.read_bytes() == b'owner' for entry in entries)


@pytest.mark.parametrize('name', ['state.json', 'STATE.JSON', 'part-000000000.partial.wav',
    'SCORE.PARTIAL.MID', 'GUARDED.PARTIAL.WAV', 'PROVENANCE.PARTIAL.JSON'])
def test_guard_reserves_receipt_and_casefolded_names(tmp_path, name):
    entry = tmp_path / name
    entry.write_bytes(b'owner')
    with pytest.raises(FileExistsError, match='Unclaimed music workspace'):
        music._reject_unclaimed_music_workspace(tmp_path, lambda: False)
    assert entry.read_bytes() == b'owner'


def test_guard_cancel_does_not_claim_or_mutate(tmp_path):
    entry = tmp_path / 'notes.txt'
    entry.write_bytes(b'owner')
    with pytest.raises(InterruptedError):
        music._reject_unclaimed_music_workspace(tmp_path, lambda: True)
    assert list(tmp_path.iterdir()) == [entry]
    assert entry.read_bytes() == b'owner'


def test_guard_rejects_dangling_reserved_symlink(tmp_path):
    entry = tmp_path / 'state.json'
    try:
        entry.symlink_to(tmp_path / 'missing')
    except OSError:
        pytest.skip('Symbolic links unavailable.')
    with pytest.raises(FileExistsError, match='Unclaimed music workspace'):
        music._reject_unclaimed_music_workspace(tmp_path, lambda: False)
    assert entry.is_symlink() and not entry.exists()
