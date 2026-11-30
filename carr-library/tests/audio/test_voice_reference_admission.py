"""Synthetic reference admission; not acoustic or native inference evidence."""
from contextlib import nullcontext
from types import SimpleNamespace
import pytest
from carr_library.audio.voice_profiles import _audio, _languages, quality_warnings, VoiceProfileStore


def audio(**updates):
    return dict(peak=.25, clipped=False, frames=24000, sample_rate=24000,
                channels=1, duration_seconds=1) | updates


@pytest.mark.parametrize('field,value', [
    ('peak', 10**400), ('peak', -10**400), ('duration_seconds', 10**400),
    ('duration_seconds', -10**400), ('frames', 10**400),
    ('peak', float('nan')), ('peak', float('inf')), ('peak', -float('inf')),
    ('duration_seconds', float('nan')), ('duration_seconds', float('inf')),
    ('duration_seconds', -float('inf')), ('peak', True), ('frames', True),
    ('duration_seconds', True), ('channels', True), ('sample_rate', True),
    ('clipped', 0), ('peak', 1.1), ('peak', -.1), ('frames', 0),
    ('frames', 28800001), ('duration_seconds', 1201),
    ('duration_seconds', 0), ('sample_rate', 7999), ('sample_rate', 192001),
    ('channels', 3), ('duration_seconds', 1.01), ('clipped', True),
], ids=lambda v: 'huge' if type(v) is int and abs(v)>10**100 else str(v))
def test_invalid_audio_is_controlled_value_error(field, value):
    with pytest.raises(ValueError, match='Invalid measured reference audio'):
        _audio(audio(**{field:value}))


@pytest.mark.parametrize('rate,frames,channels,peak,clipped,warnings', [
    (8000, 1, 1, 0, False, ('silent_reference','short_reference')),
    (8000, 9600000, 1, .5, False, ()),
    (192000, 230400000, 2, 1, True, ('clipped_reference','stereo_reference')),
    (24000, 72000, 1, .01, False, ()),
    (24000, 71999, 1, .009, False, ('quiet_reference','short_reference')),
    (24000, 24000, 2, 32767/32768, True, ('clipped_reference','short_reference','stereo_reference')),
    (24000, 72000, 1, 32766/32768, False, ()),
])
def test_valid_audio_and_warning_order(rate,frames,channels,peak,clipped,warnings):
    original=audio(sample_rate=rate,frames=frames,channels=channels,peak=peak,
                   clipped=clipped,duration_seconds=frames/rate)
    copy=_audio(original)
    assert copy == original and copy is not original
    assert quality_warnings(original)==warnings


@pytest.mark.parametrize('value', [['Ko'], ['uK'], ['eK-US'], ['en-Kxxx'],
    ['en-'+ 'a'*100000], ['uk','UK'], ['en_US','en-us'], ['en-'], ['en\x00'],
    ['uk',''], ['uk',None], [], 'uk', ['уk'], ['en-123456789']])
def test_invalid_language_identity(value):
    with pytest.raises(ValueError):
        _languages(value)


@pytest.mark.parametrize('value,expected', [(['UK'],('uk',)), (['EN_US'],('en-us',)),
    (('uk','pl','ja'),('uk','pl','ja')), (['zh-Hant-TW'],('zh-hant-tw',)),
    (['en-001'],('en-001',))])
def test_language_normalization(value,expected):
    assert _languages(value)==expected


def store(state='prepared'):
    # Exercise exact method while isolating filesystem, locking and byte verification.
    profile={'state':state,'last_version':2,'versions':[{'version':1},{'version':2}]}
    return SimpleNamespace(writer=lambda **kw:nullcontext(),
        snapshot=lambda:SimpleNamespace(profile=lambda _:profile),
        _verified_version=lambda row,cancelled:row['version'])


@pytest.mark.parametrize('value',[True,False,1.0,2.0,'1',0,-1,3,10**400],
    ids=lambda v:'huge' if type(v) is int and abs(v)>10**100 else str(v))
def test_reference_version_is_strict_integer(value):
    with pytest.raises(ValueError, match='retained voice reference version'):
        VoiceProfileStore.reference(store(),'id',version=value)


@pytest.mark.parametrize('value,expected',[(None,2),(1,1),(2,2)])
def test_reference_version_selects_exact_revision(value,expected):
    assert VoiceProfileStore.reference(store(),'id',version=value)==expected


def test_deleted_profile_never_resolved():
    with pytest.raises(ValueError,match='deleted'):
        VoiceProfileStore.reference(store('deleted'),'id',version=1)
