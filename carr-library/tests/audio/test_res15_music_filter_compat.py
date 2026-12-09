"""RES-15: file-valued filter graph compatibility, no inline fallback."""
from pathlib import Path

import pytest

from carr_library.audio import music


@pytest.mark.parametrize('build,legacy', [
    (b'ffmpeg version 6.1.1-3ubuntu5\n', True),
    (b'ffmpeg version n6.1.2\n', True),
    (b'ffmpeg version 7.1.5-0+deb13u1\n', False),
    (b'ffmpeg version 8.0\n', False),
    (b'ffmpeg version 9.1\n', False),
    (b'ffmpeg version N-123456\n', False),
    (b'not an ffmpeg build\n', False),
])
def test_file_filter_switch_for_observed_build(tmp_path, monkeypatch, build, legacy):
    seen = []
    def capture(command, **kwargs):
        seen.append(command)
        option = '-filter_complex_script' if legacy else '-/filter_complex'
        assert option in command
        assert ('-/filter_complex' if legacy else '-filter_complex_script') not in command
        script = Path(command[command.index(option) + 1])
        assert script.parent == tmp_path
        assert script.read_text(encoding='ascii').endswith('[music]')
        assert '-n' in command
    monkeypatch.setattr(music, '_run', capture)
    assert music._legacy_filter_script(build) is legacy
    music._render_procedural_chunk(
        tmp_path / 'part.wav', first_bar=0, start_frame=0, frame_count=8000,
        total_frames=8000, sample_rate=8000, tempo=90, mood='calm', seed=1,
        gain=.2, ffmpeg=Path('ffmpeg'), cancelled=lambda: False,
        legacy_filter_script=music._legacy_filter_script(build))
    assert len(seen) == 1
    assert not list(tmp_path.iterdir())
