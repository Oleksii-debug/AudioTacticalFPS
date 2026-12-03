"""Word wire regression only; no native Office or NVDA claim."""
from copy import deepcopy

import pytest

from carr_library.citations import word_records as model


@pytest.mark.parametrize('key', [1, False, None, 1.25])
@pytest.mark.parametrize('nested', [False, True])
def test_fingerprint_requires_actual_json_object_keys(key, nested):
    value = {key: 'value'}
    if nested:
        value = {'nested': [value]}
    with pytest.raises(ValueError):
        model.fingerprint(value)


def test_unicode_keys_and_values_round_trip_without_changing_digest():
    value = {'Київ': [{'é': 'e\u0301 😀'}], '1': 'actual string key'}
    assert model.parse_json(model.canonical(value)) == value
    assert model.fingerprint(model.parse_json(model.canonical(value))) == model.fingerprint(value)


def capture():
    return {'schema': 'resonance-word-capture/1', 'session': 'a' * 32,
        'document': {'hwnd': 1, 'pid': 2, 'creation_time': 3,
            'word_version': 'synthetic', 'name': 'Fixture.docx', 'full_name': 'Fixture.docx',
            'text': 'Original\r', 'outside_main_sha256': 'b' * 64, 'readonly': False,
            'protection': -1, 'track_revisions': False, 'undo_level': 0},
        'selection': {'start': 0, 'end': 0, 'story': 1}, 'fields': [],
        'controls': [{'native_id': 'foreign', 'tag': 'ZOTERO_ITEM', 'story': 3,
            'start': 10, 'end': 12, 'anchor': 4, 'text': '😀', 'locked': False, 'note_index': 1}],
        'endnotes': [{'index': 1, 'anchor': 4, 'start': 8, 'end': 15},
                     {'index': 2, 'anchor': 6, 'start': 16, 'end': 23}],
        'metadata': None, 'metadata_xml_sha256': None, 'legacy_parts': []}


@pytest.mark.parametrize('change', [
    lambda c: c['controls'][0].update(note_index=None),
    lambda c: c['controls'][0].update(note_index=2),
    lambda c: c['controls'][0].update(anchor=6),
    lambda c: c['controls'][0].update(start=7),
    lambda c: c['controls'][0].update(end=17),
    lambda c: c['endnotes'].clear(),
    lambda c: c['endnotes'][1].update(start=9),
    lambda c: c['controls'][0].update(story=1),
    lambda c: c['controls'][0].update(story=1, note_index=None),
])
def test_capture_rejects_inconsistent_native_control_geometry(change):
    value = capture()
    change(value)
    before = deepcopy(value)
    with pytest.raises(ValueError):
        model.validate_capture(value)
    assert value == before


@pytest.mark.parametrize('story', [1, 2, 3, 5])
def test_valid_capture_keeps_foreign_control_and_original_text(story):
    value = capture()
    if story != 3:
        value['controls'][0].update(story=story, note_index=None, anchor=10)
    before = deepcopy(value)
    assert model.validate_capture(value) is value
    assert value == before


def test_native_renumbering_is_allowed_when_current_geometry_matches():
    value = capture()
    value['controls'][0].update(note_index=2, start=18, end=20, anchor=6)
    assert model.validate_capture(value) is value
