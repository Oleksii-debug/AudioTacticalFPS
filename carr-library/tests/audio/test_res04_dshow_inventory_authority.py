"""DirectShow inventory contract; no physical device or Windows capture claim."""
from hashlib import sha256

import pytest
from carr_library.audio.recording import parse_devices


def listing(*lines):
    return '\n'.join(lines).encode('utf-8')


@pytest.mark.parametrize('lines', [
    ('[other @ a] "Unrelated" (audio)', '[other @ a] Alternative name "@device_other"'),
    ('[dshow @ a] "Mic" (audio)', '[dshow @ b] Alternative name "@device_other"'),
    ('[dshow @ a] "Mic" (audio)', '[other @ a] Alternative name "@device_other"'),
    ('[dshow @ a] DirectShow audio devices', '[dshow @ a] "Mic"',
     '[dshow @ a] DirectShow video devices', '[dshow @ a] Alternative name "@device_camera"'),
    ('[dshow @ a] DirectShow audio devices', '[dshow @ a] "Mic"',
     '[dshow @ b] "Camera"', '[dshow @ b] Alternative name "@device_camera"'),
    ('[dshow @ a] DirectShow audio devices', '[dshow @ a] "Mic"',
     '[dshow @ a] DirectShow audio devices', '[dshow @ a] Alternative name "@device_orphan"'),
    ('"Mic" (audio)', 'Alternative name "@device_unowned"'),
])
def test_unowned_or_cross_section_identity_is_not_a_microphone(lines):
    assert parse_devices(listing(*lines)) == ()


@pytest.mark.parametrize('lines', [
    ('[dshow @ a] "Мікрофон" (audio)', '[dshow @ a] Alternative name "@device_correct"'),
    ('[dshow @ a] DirectShow audio devices', '[dshow @ a] "Мікрофон"',
     '[dshow @ a] Alternative name "@device_correct"'),
    ('[dshow @ a] DirectShow audio devices (some may be both video and audio devices)',
     '[dshow @ a] "Мікрофон"', '[dshow @ a] Alternative name "@device_correct"'),
    ('[dshow @ a] "Мікрофон" (audio)', '[other @ a] diagnostic',
     '[dshow @ a] Alternative name "@device_correct"'),
    ('[dshow @ a] "Мікрофон" (audio)', '[other @ a] "Wrong" (audio)',
     '[dshow @ a] Alternative name "@device_correct"'),
    ('[dshow @ a] "Camera" (video)', '[dshow @ a] Alternative name "@device_camera"',
     '[dshow @ a] "Мікрофон" (audio)', '[dshow @ a] Alternative name "@device_correct"'),
])
def test_modern_and_legacy_listing_preserve_owned_unicode_identity(lines):
    device, = parse_devices(listing(*lines))
    assert device.name == 'Мікрофон'
    assert device.alternative == '@device_correct'
    assert device.id == sha256(b'@device_correct').hexdigest()
    assert device.backend == 'dshow'


def test_same_display_name_distinct_device_identity():
    devices = parse_devices(listing('[dshow @ a] "Mic" (audio)',
        '[dshow @ a] Alternative name "@device_one"', '[dshow @ a] "Mic" (audio)',
        '[dshow @ a] Alternative name "@device_two"'))
    assert [d.name for d in devices] == ['Mic', 'Mic']
    assert len({d.id for d in devices}) == 2


def test_duplicate_owned_identity_fails_closed():
    with pytest.raises(ValueError, match='repeats a device identity'):
        parse_devices(listing('[dshow @ a] "Mic" (audio)',
            '[dshow @ a] Alternative name "@device_one"', '[dshow @ a] "Mic" (audio)',
            '[dshow @ a] Alternative name "@device_one"'))


def test_malformed_owned_alternative_fails_closed():
    with pytest.raises(ValueError, match='invalid alternative identity'):
        parse_devices(listing('[dshow @ a] "Mic" (audio)', '[dshow @ a] Alternative name invalid'))
