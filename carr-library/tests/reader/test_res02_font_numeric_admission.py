"""Bound font sizes before float conversion, including retained JSON."""
from dataclasses import asdict
import json

import pytest

from carr_library.reader import appearance as state


@pytest.mark.parametrize('points', [10**309, -(10**309), 10**1000, -(10**1000)])
def test_oversized_integer_font_size_reports_validation(points):
    with pytest.raises(ValueError, match='between 4 and 144'):
        state.ReaderFont('Local Test Face', points)


@pytest.mark.parametrize('points', [10**309, -(10**309), 10**1000, -(10**1000)])
def test_retained_font_size_reports_validation(points):
    preferences = asdict(state.ReaderAppearancePreferences(state.ReaderFont('Local Test Face', 12)))
    preferences['font']['points'] = points
    raw = json.dumps({'schema': 1, 'preferences': preferences}).encode('utf-8')
    assert len(raw) < state.MAX_APPEARANCE_BYTES
    with pytest.raises(ValueError, match='between 4 and 144'):
        state.validate_appearance(raw)


@pytest.mark.parametrize('points', [4, 144, 4.5, 143.5])
def test_valid_font_size_roundtrip(points):
    preferences = state.ReaderAppearancePreferences(state.ReaderFont('Український шрифт', points))
    raw = json.dumps({'schema': 1, 'preferences': asdict(preferences)}, ensure_ascii=False).encode('utf-8')
    assert state.validate_appearance(raw) == preferences


@pytest.mark.parametrize('points', [True, float('nan'), float('inf'), -float('inf'), 3.9, 144.1])
def test_invalid_font_size_still_rejected(points):
    with pytest.raises(ValueError, match='between 4 and 144'):
        state.ReaderFont('Local Test Face', points)
