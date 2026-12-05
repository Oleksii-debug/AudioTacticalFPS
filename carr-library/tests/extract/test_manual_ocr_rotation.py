"""Explicit raster intent and persisted configuration; no automatic recovery claim."""
from dataclasses import asdict
from hashlib import sha256
import json
import subprocess

import pytest
from PIL import Image

from carr_library.extract import ocr_languages as presets
from carr_library.extract.page_ocr import Config, config_dict, _manual_ocr_raster
from carr_library.ingest.publication_identity import validate_configuration


@pytest.mark.parametrize('angle', [True, False, None, '90', 90.0, -90, 45, 360])
def test_rotation_requires_an_explicit_supported_integer(angle):
    with pytest.raises(ValueError, match='clockwise degrees'):
        Config(rotation_clockwise=angle)


def test_default_serialization_keeps_exact_legacy_bytes():
    old = asdict(Config())
    assert old.pop('automatic_languages') is False
    assert old.pop('rotation_clockwise') == 0
    assert len(old) == 9
    encode = lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    assert encode(config_dict(Config())) == encode(old)
    assert encode(config_dict(Config(rotation_clockwise=0))) == encode(old)
    assert validate_configuration(old) == Config()


@pytest.mark.parametrize('angle', [90, 180, 270])
@pytest.mark.parametrize('automatic', [False, True])
def test_request_config_round_trip_is_exact_and_nonzero_only(angle, automatic):
    selected = Config(rotation_clockwise=angle, automatic_languages=automatic)
    serialized = config_dict(selected)
    assert serialized['rotation_clockwise'] == angle
    assert validate_configuration(serialized) == selected
    for bad in (0, True, 90.0, '90', 360):
        with pytest.raises(ValueError, match='configuration'):
            validate_configuration(dict(serialized, rotation_clockwise=bad))


def test_zero_rotation_never_copies_hashes_or_consumes_extra_budget():
    with Image.new('RGB', (3, 2)) as source:
        def unexpected():
            pytest.fail('Zero must retain the existing raster path.')
        actual, evidence = _manual_ocr_raster(source, 0, unexpected)
        assert actual is source and evidence is None


@pytest.mark.parametrize('angle,size,order', [
    (90, (2, 3), [3, 0, 4, 1, 5, 2]),
    (180, (3, 2), [5, 4, 3, 2, 1, 0]),
    (270, (2, 3), [2, 5, 1, 4, 0, 3]),
])
def test_exact_clockwise_pixels_original_digest_and_derived_frame(angle, size, order):
    pixels = [(i * 37, i * 19, i * 11) for i in range(6)]
    with Image.new('RGB', (3, 2)) as source:
        source.putdata(pixels)
        before = source.tobytes()
        result, evidence = _manual_ocr_raster(source, angle, lambda: 10)
        with result:
            assert result.size == size
            assert [result.getpixel((x, y)) for y in range(size[1]) for x in range(size[0])] == [pixels[i] for i in order]
            assert evidence == dict(authority='explicit_user_selection', clockwise_degrees=angle,
                source_size=(3, 2), source_rgb_sha256=sha256(before).hexdigest(),
                transformed_size=size, transformed_rgb_sha256=sha256(result.tobytes()).hexdigest(),
                coordinate_frame='manual_rotation_pixels_top_left')
        assert source.size == (3, 2) and source.tobytes() == before


@pytest.mark.parametrize('size', [(800, 900), (400000, 2)])
def test_strip_fingerprint_matches_row_major_bytes_with_budget_checks(size):
    calls = []
    with Image.new('RGB', size, (17, 91, 220)) as source:
        result, evidence = _manual_ocr_raster(source, 90, lambda: calls.append(True))
        with result:
            assert evidence['source_rgb_sha256'] == sha256(source.tobytes()).hexdigest()
            assert evidence['transformed_rgb_sha256'] == sha256(result.tobytes()).hexdigest()
    assert len(calls) >= 9


@pytest.mark.parametrize('failure', [InterruptedError('stopped'),
    subprocess.TimeoutExpired('rotation', 1)])
def test_budget_failure_closes_derived_raster_without_modifying_original(monkeypatch, failure):
    transformed = []
    transpose = Image.Image.transpose
    def capture(image, operation):
        result = transpose(image, operation)
        transformed.append(result)
        return result
    monkeypatch.setattr(Image.Image, 'transpose', capture)
    calls = 0
    def remaining():
        nonlocal calls
        calls += 1
        if calls == 4:
            raise failure
        return 10
    with Image.new('RGB', (3, 2), 'red') as source:
        before = source.tobytes()
        with pytest.raises(type(failure)):
            _manual_ocr_raster(source, 90, remaining)
        assert source.tobytes() == before
    assert len(transformed) == 1
    with pytest.raises(ValueError, match='closed'):
        transformed[0].getpixel((0, 0))


@pytest.mark.parametrize('version,extra', [
    (1, {}),
    (2, {'model_pack_path': '/reviewed/models', 'model_pack_sha256': 'a' * 64}),
    (3, {'model_profile': 'fast'}),
    (4, {'automatic_languages': True}),
])
def test_legacy_presets_are_read_unchanged_and_v5_only_when_rotation_needed(tmp_path, version, extra):
    if 'model_pack_path' in extra:
        extra = dict(extra, model_pack_path=str(tmp_path / 'reviewed-models'))
    row = dict(name='Earlier setting', languages='eng+ukr', orientation=False,
               model_policy='default', **extra)
    raw = json.dumps(dict(version=version, presets=[row]), ensure_ascii=False).encode()
    path = tmp_path / presets.FILENAME
    path.write_bytes(raw)
    assert presets.load_presets(tmp_path) == (row,)
    assert path.read_bytes() == raw
    presets.store_preset(tmp_path, 'Explicit quarter turn', Config(rotation_clockwise=270))
    saved = presets.validate_presets_bytes(path.read_bytes())
    assert saved['version'] == 5 and saved['presets'][0] == row
    assert saved['presets'][1]['rotation_clockwise'] == 270
    assert presets.load_presets(tmp_path) == tuple(saved['presets'])
    presets.delete_preset(tmp_path, 'Explicit quarter turn')
    restored = presets.validate_presets_bytes(path.read_bytes())
    assert restored == dict(version=version, presets=[row])


@pytest.mark.parametrize('version,angle', [(1, 90), (2, 90), (3, 90), (4, 90),
    (5, 0), (5, True), (5, 90.0), (5, '90'), (5, -90), (5, 360), (5, None)])
def test_noncanonical_rotation_presets_are_rejected(version, angle):
    row = dict(name='Invalid', languages='eng', orientation=False, model_policy='default')
    if angle is not None:
        row['rotation_clockwise'] = angle
    with pytest.raises(ValueError):
        presets.validate_presets_bytes(json.dumps(dict(version=version, presets=[row])).encode())
