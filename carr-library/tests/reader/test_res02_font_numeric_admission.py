"""Reader appearance must reject out-of-range numbers without float overflow."""
from dataclasses import asdict
import json

import pytest

from carr_library.reader.appearance import (
    ReaderFont, ReaderAppearancePreferences, validate_appearance,
)


@pytest.mark.parametrize('points', [10**309, -(10**309), 10**1000, -(10**1000),
                                    float('nan'), float('inf'), -float('inf'), True,
                                    3.999, 144.001, '12', None])
def test_invalid_points_are_value_errors(points):
    with pytest.raises(ValueError, match='font size'):
        ReaderFont('Local Test Face', points)


@pytest.mark.parametrize('points', [10**309, -(10**309), 10**1000, -(10**1000)],
                         ids=['positive309', 'negative309', 'positive1000', 'negative1000'])
def test_bounded_saved_json_rejects_huge_integral_points(points):
    value = {'schema': 1, 'preferences': asdict(ReaderAppearancePreferences(
        ReaderFont('Local Test Face', 12)))}
    value['preferences']['font']['points'] = points
    raw = json.dumps(value, allow_nan=False).encode('utf-8')
    assert len(raw) < 4096
    with pytest.raises(ValueError, match='font size'):
        validate_appearance(raw)


@pytest.mark.parametrize('points', [4, 4.0, 13.5, 144, 144.0])
def test_valid_points_keep_exact_numeric_value(points):
    font = ReaderFont('Local Test Face', points)
    raw = json.dumps({'schema': 1, 'preferences': asdict(
        ReaderAppearancePreferences(font))}, allow_nan=False).encode('utf-8')
    restored = validate_appearance(raw).font
    assert restored == font
    assert type(restored.points) is type(points)
