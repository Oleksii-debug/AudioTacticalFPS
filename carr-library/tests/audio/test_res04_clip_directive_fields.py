"""Typed clip fields must round-trip through the one-line Studio script."""
from dataclasses import replace
import shlex

import pytest
from carr_library.audio.clips import clip_directive
from carr_library.audio.models import Clip


@pytest.mark.parametrize('separator', ['\n', '\r', '\r\n', '\x85', '\u2028', '\u2029'])
@pytest.mark.parametrize('suffix', ['second line', ''])
def test_title_cannot_create_a_second_script_line(separator, suffix):
    with pytest.raises(ValueError, match='Clip title'):
        Clip('clip-one', 'sound.wav', title='first' + separator + suffix)


@pytest.mark.parametrize('separator', ['\x85', '\u2028', '\u2029'])
def test_portable_asset_must_also_be_one_script_line(separator):
    with pytest.raises(ValueError, match='Clip asset'):
        Clip('clip-one', 'first' + separator + 'second.wav')


@pytest.mark.parametrize('surrogate', ['\ud800', '\udfff'])
def test_title_must_be_utf8_serializable(surrogate):
    with pytest.raises(ValueError, match='Clip title'):
        Clip('clip-one', 'sound.wav', title='title' + surrogate)


@pytest.mark.parametrize('title', ['', 'Український голос', 'O\'Brien [take 2]', '  stereo  ', 'a\tb', '🎵', 'x'*500])
def test_valid_title_remains_literal_in_single_directive(title):
    original = Clip('clip-one', 'звук [2].wav', title=title)
    directive = clip_directive(original)
    assert directive.splitlines() == [directive]
    directive.encode('utf-8')
    tokens = shlex.split(directive[1:-1], posix=True)
    assert tokens[:3] == ['clip', original.asset, 'id=clip-one']
    fields = dict(token.split('=', 1) for token in tokens[2:])
    assert fields.get('title', '') == title


def test_replacement_rejects_bad_title_without_changing_original():
    original = Clip('clip-one', 'sound.wav', title='original')
    with pytest.raises(ValueError, match='Clip title'):
        replace(original, title='new\n[duration 7]')
    assert original.title == 'original'
