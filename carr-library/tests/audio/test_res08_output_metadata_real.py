"""Real FFmpeg output can decode successfully while reviewed metadata is absent."""
from pathlib import Path

import pytest

from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.media_types import ConversionPreset
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.mark.parametrize('format', ('wav', 'flac', 'mp3', 'ogg', 'opus', 'm4a', 'm4b', 'aiff', 'aac', 'wma'))
def test_real_decodable_output_with_missing_metadata_is_not_verified(tmp_path, format):
    binary = Path(resolve_ffmpeg())
    probe = binary.with_name('ffprobe.exe' if binary.suffix.lower() == '.exe' else 'ffprobe')
    budget = AudioBudget(timeout=30, max_output_bytes=32 * 1024**2, threads=1)
    cancelled = lambda: False
    expected = ConversionPreset(format=format, title=' Україна 🎵 ',
                                artist='Ім’я = е\u0301', album='Альбом')
    for correct in (True, False):
        target = tmp_path / f'звук-{correct}.{format}'
        selected = expected if correct else ConversionPreset(format=format)
        worker._run([binary, '-hide_banner', '-nostdin', '-v', 'error', '-n',
                     '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
                     '-map_metadata', '-1', '-map_chapters', '-1',
                     *worker.encoding_options(selected), target],
                    cancelled=cancelled, budget=budget, watch=(target,))
        # Both outputs are decodable and have the same reviewed geometry.
        worker._run([binary, '-hide_banner', '-nostdin', '-v', 'error', '-xerror',
                     '-i', target, '-f', 'null', '-'],
                    cancelled=cancelled, budget=budget)
        _, video, streams = worker.probe_media(probe, target, cancelled=cancelled, budget=budget)
        assert not video and len(streams) == 1
        assert (streams[0].sample_rate, streams[0].channels) == (48000, 2)
        if correct:
            worker.probe_media(probe, target, cancelled=cancelled, budget=budget,
                               expected_preset=expected)
        else:
            with pytest.raises(ValueError, match='metadata: title'):
                worker.probe_media(probe, target, cancelled=cancelled, budget=budget,
                                   expected_preset=expected)
