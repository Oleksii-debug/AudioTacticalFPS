"""Exact released OCR wire identities and current explicit automatic selection."""
from dataclasses import asdict
import json

import pytest

from carr_library.application import LibraryApp
from carr_library.extract.page_ocr import Config, ExtendedConfig, config_from_dict, reviewed_config
from carr_library.extract.ocr_languages import (
    PRESET_FILE, validate_presets_bytes, load_presets, store_preset,
)
from carr_library.ingest.publication_identity import validate_configuration
from carr_library.ingest.source_profiles import OriginalTextProfile
from carr_library.ingest.worker import load_request
from carr_library.ui.ocr_options import config_summary
from carr_library.ui.ocr_selection import selected_config


def wire(size):
    data = asdict(Config(languages='eng+ukr', dpi=200, timeout=45))
    if size in (7, 8):
        data.pop('model_pack_path')
        data.pop('model_pack_sha256')
    if size in (8, 10):
        data['automatic_languages'] = True
    assert len(data) == size
    return data


@pytest.mark.parametrize('size', [7, 8, 9, 10])
def test_exact_wire_shape_is_preserved_until_explicit_current_review(size):
    before = wire(size)
    decoded = config_from_dict(before)
    assert asdict(decoded) == before == asdict(validate_configuration(before))
    assert decoded.automatic_languages is (size in (8, 10))
    reviewed = reviewed_config(decoded, languages='ukr+eng')
    expected = asdict(Config(languages='ukr+eng', dpi=200, timeout=45))
    if size in (8, 10):
        expected['automatic_languages'] = True
    assert asdict(reviewed) == expected
    assert asdict(decoded) == before
    selected = selected_config('installed', ('ukr', 'eng'), ('ukr', 'eng'), initial=decoded)
    assert asdict(selected) == expected
    manual = selected_config('installed', ('ukr',), ('ukr', 'eng'), initial=decoded,
                             automatic_languages=False)
    assert type(manual) is Config and not manual.automatic_languages
    assert manual.dpi == 200 and manual.timeout == 45


@pytest.mark.parametrize('size', [7, 8, 9, 10])
def test_real_current_owned_import_preserves_released_configuration_identity(tmp_path, size):
    original = tmp_path / 'actual.txt'
    raw = 'Перевірений оригінал\fUnchanged second field'.encode('utf-8')
    original.write_bytes(raw)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Exact released OCR identity')
    before = wire(size)
    try:
        result = app.import_file(workspace, original, config=config_from_dict(before),
            source_profile=OriginalTextProfile(len(raw), len(raw), 2), timeout=30)
        assert result['state'] == 'complete', result
        request = load_request(app.root, result['request_id'])
        assert request['config'] == before
        assert request['state'] == 'complete' and len(request['attempt']) == 32
        with app.read(workspace) as db:
            receipt = db.execute('SELECT attempt FROM import_publication WHERE request_id=?',
                                 (result['request_id'],)).fetchone()
            assert receipt[0] == request['attempt']
        assert original.read_bytes() == raw
        hit = app.search_page(workspace, 'Unchanged second field', limit=5).results[0]
        assert app.copy(workspace, hit.ref, result['id'], 'quote') == 'Unchanged second field'
    finally:
        close = getattr(app, 'close_search', None)
        if close is not None:
            assert close()


@pytest.mark.parametrize('change', [
    {'automatic_languages': 1}, {'automatic_languages': None}, {'automatic_languages': 'auto'},
    {'dpi': True}, {'timeout': 1.0}, {'max_pixels': False}, {'unknown': 'field'},
])
def test_config_codec_rejects_noncanonical_or_untyped_fields(change):
    data = wire(10)
    data.update(change)
    with pytest.raises((ValueError, TypeError)):
        config_from_dict(data)


def test_manual_preset_bytes_remain_exact_and_automatic_is_explicit_v4(tmp_path):
    manual = Config(languages='ukr+eng', dpi=200, timeout=45)
    store_preset(tmp_path, 'Manual', manual)
    original = (tmp_path / PRESET_FILE).read_bytes()
    expected = {'version': 1, 'presets': [{'name': 'Manual', 'languages': 'ukr+eng',
                'model_policy': 'default', 'orientation': False}]}
    assert original == (json.dumps(expected, ensure_ascii=False, sort_keys=True,
                                   separators=(',', ':')) + '\n').encode('utf-8')
    automatic = ExtendedConfig(languages='eng+ukr', model_profile='best')
    store_preset(tmp_path, 'Automatic', automatic)
    data = validate_presets_bytes((tmp_path / PRESET_FILE).read_bytes())
    assert data['version'] == 4 and data['presets'][0] == expected['presets'][0]
    assert data['presets'][1]['automatic_languages'] is True
    assert data['presets'][1]['model_profile'] == 'best'
    assert tuple(data['presets']) == load_presets(tmp_path)
    assert 'automatic selection from this pool' in config_summary(automatic)
    assert 'automatic selection' not in config_summary(manual)
    for version in (1, 2, 3):
        malformed = dict(data, version=version)
        with pytest.raises(ValueError):
            validate_presets_bytes(json.dumps(malformed).encode())
    data['presets'][1]['automatic_languages'] = 1
    with pytest.raises(ValueError):
        validate_presets_bytes(json.dumps(data).encode())
