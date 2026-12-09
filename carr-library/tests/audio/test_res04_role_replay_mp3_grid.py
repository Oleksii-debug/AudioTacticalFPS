"""Remaining Studio mp3 rate grid; separate bounded strict CI suite.

The original two-rate replay suite remains the shared executable oracle.
No alternate controller, renderer, player, assertions or runtime.
"""
import pytest

from tests.audio import test_res04_role_render_replay as replay


@pytest.mark.parametrize('rate', [16000, 22050, 24000, 44100, 96000])
def test_mp3_remaining_rate_grid(tmp_path, rate):
    replay.test_saved_scene_published_master_and_stems_play_exact_pcm(tmp_path, rate, "mp3")
