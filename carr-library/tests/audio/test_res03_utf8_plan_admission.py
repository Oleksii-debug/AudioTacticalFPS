"""Reject non-UTF-8 authored production text before hashing or publishing."""
from dataclasses import replace
import hashlib
import json

import pytest

from carr_library.audio.models import (
    Clip, Line, Marker, ProductionPlan, Role, Scene, Sound, canonical, digest, text,
)
from carr_library.audio.production import parse_script


@pytest.mark.parametrize('bad', [
    '\ud800', '\udfff', 'Привіт\udabc', '\ud83d\ude00',
    'left\ud800right', json.loads('"\\ud800"'),
])
def test_invalid_unicode_rejected_at_admission(bad):
    with pytest.raises(ValueError, match='valid Unicode'):
        text(bad, 'Line text', 100000)


@pytest.mark.parametrize('valid', [
    'Приві́т', 'Hello 😀', '𐍈', 'line\r\nline', 'a\tb', 'а\u2028б', '',
])
def test_valid_text_preserves_exact_utf8_digest(valid):
    assert text(valid, 'Script', empty=True) == valid
    expected = hashlib.sha256(json.dumps(
        {'text': valid}, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False,
    ).encode()).hexdigest()
    assert digest({'text': valid}) == expected


@pytest.mark.parametrize('value', ['\x00', 'a\x1fb', 'a\fb'])
def test_existing_control_rejection(value):
    with pytest.raises(ValueError, match='control character'):
        text(value, 'Script')


def test_formfeed_retained_for_narration():
    assert text('а\fб', 'Narration', allow_formfeed=True) == 'а\fб'


@pytest.mark.parametrize('builder', [
    lambda bad: Role(bad),
    lambda bad: Role('Narrator', voice=bad),
    lambda bad: Role('Narrator', language=bad),
    lambda bad: Line('line', 'Narrator', bad),
    lambda bad: Scene('scene', bad, (Line('line', 'Narrator', 'Hello'),)),
    lambda bad: Marker('marker', 'scene', 0, bad),
    lambda bad: Sound('sound', bad),
    lambda bad: Clip('clip', 'sample.wav', title=bad),
    lambda bad: replace(parse_script('Narrator: Hello'), title=bad),
    lambda bad: replace(parse_script('Narrator: Hello'), original_script=bad),
    lambda bad: parse_script('Narrator: ' + bad),
])
def test_typed_and_script_entry_points_reject_malformed_text(builder):
    with pytest.raises(ValueError, match='valid Unicode'):
        builder('text\ud800')


@pytest.mark.parametrize('field', ['title', 'original_script', 'role', 'line'])
def test_legacy_json_plan_rejects_escaped_unpaired_surrogate(field):
    value = json.loads(canonical(parse_script('Narrator: Hello').to_dict()))
    bad = json.loads('"\\udfff"')
    if field in ('title', 'original_script'):
        value[field] = bad
    elif field == 'role':
        value['roles'][0]['voice'] = bad
    else:
        value['scenes'][0]['events'][0]['text'] = bad
    with pytest.raises(ValueError, match='valid Unicode'):
        ProductionPlan.from_dict(value)


def test_valid_multilingual_plan_roundtrip_keeps_author_text_and_identity():
    source = '[role Host language=uk]\r\n[role Guest language=en]\r\n' \
             '# Розділ 1\r\nHost: Приві́т, світе!\r\nGuest: Hello 😀'
    plan = parse_script(source)
    raw = canonical(plan.to_dict()).encode('utf-8')
    restored = ProductionPlan.from_dict(json.loads(raw))
    assert restored == plan
    assert restored.original_script == source
    assert restored.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
    assert canonical(restored.to_dict()).encode('utf-8') == raw
    assert digest(restored.to_dict()) == digest(plan.to_dict())
