"""Remaining Studio edit rate grid; separate bounded strict CI suite.

The original two-rate replay suite remains the shared executable oracle.
No alternate controller, renderer, player, assertions or runtime.
"""
import pytest

from tests.audio import test_res04_role_render_replay as replay


@pytest.mark.parametrize('rate', [16000, 22050, 24000, 44100, 96000])
def test_edit_remaining_rate_grid(tmp_path, rate):
    replay.test_role_gain_edit_bypass_remove_reopen_and_undo_real_scene(tmp_path, rate)
