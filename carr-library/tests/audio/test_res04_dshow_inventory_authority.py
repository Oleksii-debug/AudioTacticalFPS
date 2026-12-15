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

    # A diagnostic from the same owner is not a device or alternative row.
    # Preserve the fixed CI case cardinality while checking all six boundaries.
    for prefix in ('diagnostic: ', 'unrecognized row: ', 'warning: '):
        with pytest.raises(ValueError, match='invalid alternative identity'):
            parse_devices(listing('[dshow @ a] "Mic" (audio)',
                                  '[dshow @ a] ' + prefix + 'Alternative name "@device_wrong"'))
        device, = parse_devices(listing('[dshow @ a] "Previous" (audio)',
            '[dshow @ a] ' + prefix + '"Not a microphone" (audio)',
            '[dshow @ a] Alternative name "@device_wrong"',
            '[dshow @ a] "Поточний" (audio)',
            '[dshow @ a] Alternative name "@device_correct"'))
        assert device.name == 'Поточний'
        assert device.alternative == '@device_correct'
        assert device.id == sha256(b'@device_correct').hexdigest()


# FFmpeg 9.1, signed VB-CABLE on Windows x64. Original stderr from native
# run 48504370135; neither enumeration nor this reproduction records audio.
_INPUT = '[in#0 @ 0000029b35919ec0]'
_ALTERNATIVE = (r'@device_cm_{33D9A762-90C8-11D0-BD43-00A0C911CE86}'
                r'\wave_{6A1326DD-F295-4974-921F-CFA128E41892}')
_AUDIO = _INPUT + ' "CABLE Output (VB-Audio Virtual Cable)" (audio)'
_IDENTITY = _INPUT + '   Alternative name "' + _ALTERNATIVE + '"'


def test_pinned_ffmpeg_91_exact_native_audio_inventory():
    raw = ('\r\n'.join((_INPUT + ' Could not enumerate video devices (or none found).',
                        _AUDIO, _IDENTITY, 'Error opening input file dummy.')) + '\r\n').encode()
    assert sha256(raw).hexdigest() == 'f5e8e8f06a1eb34639e340c9d6df7547dafbc7586ca015c622455cae0ee85ceb'
    device, = parse_devices(raw)
    assert device.name == 'CABLE Output (VB-Audio Virtual Cable)'
    assert device.backend == 'dshow'
    assert device.alternative == _ALTERNATIVE
    assert device.id == sha256(_ALTERNATIVE.encode()).hexdigest()


@pytest.mark.parametrize('owner', [
    '[in#1 @ 0000029b35919ec0]', '[in#0:0 @ 0000029b35919ec0]',
    '[in#0 @ 0000029b35919ec1]', '[dshow @ 0000029b35919ec0]',
    '[in#0 @ 0000029b35919ecZ]', '[in#0 @ 0000029b35919ec]',
    '[in#0 @ 0000029b35919ec00]', '[out#0 @ 0000029b35919ec0]',
])
def test_ffmpeg_91_device_and_alternative_need_the_same_input_owner(owner):
    assert parse_devices(listing(_AUDIO, _IDENTITY.replace(_INPUT, owner))) == ()
    assert parse_devices(listing(_AUDIO.replace(_INPUT, owner), _IDENTITY)) == ()


@pytest.mark.parametrize('name', [
    '"Camera" (video)', '"Unknown" (none)', '"Not tagged"',
    'diagnostic: "Unrelated" (audio)', '"Extra" (audio) diagnostic',
])
def test_ffmpeg_91_requires_explicit_complete_audio_row(name):
    assert parse_devices(listing(_INPUT + ' DirectShow audio devices',
                                 _INPUT + ' ' + name, _IDENTITY)) == ()


def test_ffmpeg_91_stale_identity_duplicate_and_malformed_input_fail_closed():
    assert parse_devices(listing(_AUDIO, '[in#1 @ 0000029b35919ec0] "Wrong" (audio)', _IDENTITY)) == ()
    assert parse_devices(listing(_AUDIO, _INPUT + ' "Wrong" (none)', _IDENTITY)) == ()
    with pytest.raises(ValueError, match='repeats a device identity'):
        parse_devices(listing(_AUDIO, _IDENTITY, _AUDIO, _IDENTITY))
    with pytest.raises(ValueError, match='invalid alternative identity'):
        parse_devices(listing(_AUDIO, _IDENTITY.replace('Alternative', 'diagnostic Alternative')))
    with pytest.raises(ValueError, match='unambiguous DirectShow'):
        parse_devices(listing(_AUDIO, _IDENTITY.replace(_ALTERNATIVE, '@device_unsafe:other')))
    with pytest.raises(UnicodeDecodeError):
        parse_devices(listing(_AUDIO, _IDENTITY) + b'\xff')


@pytest.mark.parametrize('streaming', [False, True], ids=['take', 'monitor'])
def test_ffmpeg_91_output_queue_does_not_prevent_opening_dshow_input(tmp_path, streaming):
    """The pinned 9.1 parser rejects output-only options before the input URL."""
    from carr_library.audio.capture_types import AudioBudget
    from carr_library.audio.recording import RecordingOptions, RecordingService

    device, = parse_devices(listing(_AUDIO, _IDENTITY))
    service = RecordingService(tmp_path.resolve())
    options = RecordingOptions(max_seconds=60, sample_rate=24000, channels=1)
    target = tmp_path / 'segment-000.wav'
    command = service._command(device, target, options, AudioBudget(), 60, streaming=streaming)
    assert command.count('-i') == 1
    position = command.index('-i')
    before, after = command[:position], command[position + 2:]
    assert command[position + 1] == 'audio=' + _ALTERNATIVE
    assert before[before.index('-f') + 1] == 'dshow'
    assert before[before.index('-rtbufsize') + 1] == '16M'
    assert '-thread_queue_size' not in before
    assert after.count('-thread_queue_size') == 1
    assert after[after.index('-thread_queue_size') + 1] == '128'
    assert after[after.index('-f') + 1] == 'wav'
    assert after[-1] == str(target)
    assert ('-flush_packets' in after) == streaming


@pytest.mark.parametrize('intervening', [
    '"Unclassified device" (none)',
    '"Auxiliary device" (subtitle)',
    '"Incomplete audio row" (audio) diagnostic',
    '"Unfinished device row',
    'Device enumeration interrupted',
])
def test_legacy_unknown_owned_row_clears_previous_microphone(intervening):
    raw = listing('[dshow @ a] "Previous microphone" (audio)',
                  '[dshow @ a] ' + intervening,
                  '[dshow @ a] Alternative name "@device_unclassified"',
                  '[dshow @ a] "Поточний мікрофон" (audio)',
                  '[dshow @ a] Alternative name "@device_current"')
    device, = parse_devices(raw)
    assert device.name == 'Поточний мікрофон'
    assert device.alternative == '@device_current'
    assert device.id == sha256(b'@device_current').hexdigest()
    assert parse_devices(raw) == (device,)


@pytest.mark.parametrize('lines', [
    ('[dshow @ a] "Мікрофон" (audio)', '[dshow @ a] Alternative name "@device_current"'),
    ('[dshow @ a] DirectShow audio devices', '[dshow @ a] "Мікрофон"',
     '[dshow @ a] Alternative name "@device_current"'),
    ('[dshow @ a] "Мікрофон" (audio)', '[other @ a] diagnostic',
     '[dshow @ a] Alternative name "@device_current"'),
    ('[dshow @ a] "Other" (audio)', '[dshow @ a] "Camera" (video)',
     '[dshow @ a] Alternative name "@device_video"', '[dshow @ a] "Мікрофон" (audio)',
     '[dshow @ a] Alternative name "@device_current"'),
    ('[in#0 @ 0000029b35919ec0] "Мікрофон" (audio)',
     '[in#0 @ 0000029b35919ec0] Alternative name "@device_current"'),
])
def test_legacy_and_current_complete_rows_still_enumerate(lines):
    raw = listing(*lines)
    device, = parse_devices(raw)
    assert device.name == 'Мікрофон'
    assert device.alternative == '@device_current'
    assert device.id == sha256(b'@device_current').hexdigest()
    assert parse_devices(raw) == (device,)
