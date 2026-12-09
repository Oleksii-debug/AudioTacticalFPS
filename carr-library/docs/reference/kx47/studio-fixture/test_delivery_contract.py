"""Regression for sparse language overrides and actual synthesis routing."""
import struct
import wave

import pytest
from carr_library.audio.production import _srt_document
from carr_library.audio.models import SAMPLE_RATES

from verify_selective_render import (
    PAUSE_FRAMES, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES,
    verify_delivery_events, verify_synthesis_requests, verify_line_timing, verify_srt_cues,
    verify_caption_identity, verify_chapter_pcm,
)


def events_for(profiles, overrides):
    return [dict(delivery={'profile': profile}, pause_after_frames=PAUSE_FRAMES[profile],
                 **({'language': override} if override is not None else {}))
            for profile, override in zip(profiles, overrides)]


@pytest.mark.parametrize('count', [1, 5, 24])
def test_inherited_role_language_is_not_a_timeline_override(count):
    profiles = tuple(SHORT_PROFILES[i % 5] for i in range(count))
    overrides = (None,) * count
    verify_delivery_events(events_for(profiles, overrides), profiles, overrides)


def test_short_explicit_override_survives():
    verify_delivery_events(events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES),
                           SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


@pytest.mark.parametrize('index', [0, 2, 3, 4])
@pytest.mark.parametrize('value', [None, 'en', 'uk'])
def test_unexpected_override_rejected(index, value):
    events = events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)
    events[index]['language'] = value
    with pytest.raises(AssertionError, match='language override'):
        verify_delivery_events(events, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


@pytest.mark.parametrize('value', [None, 'en', '', 'UK'])
def test_wrong_explicit_override_rejected(value):
    events = events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)
    events[1]['language'] = value
    with pytest.raises(AssertionError, match='language override'):
        verify_delivery_events(events, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


def test_missing_explicit_override_rejected():
    events = events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)
    del events[1]['language']
    with pytest.raises(AssertionError, match='language override'):
        verify_delivery_events(events, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


@pytest.mark.parametrize('field', ['delivery', 'pause_after_frames', 'count'])
def test_other_delivery_authority_remains(field):
    events = events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)
    if field == 'count':
        events.pop()
    elif field == 'delivery':
        events[0][field] = {'profile': 'dry'}
    else:
        events[0][field] += 1
    with pytest.raises(AssertionError):
        verify_delivery_events(events, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


def test_synthesis_routing_uses_voice_language_and_text():
    expected = [('fixture:guide', 'en', 'Hello'), ('fixture:guest', 'uk', 'Привіт')]
    verify_synthesis_requests(expected, expected)


@pytest.mark.parametrize('bad', [
    [('fixture:guide', 'uk', 'Hello'), ('fixture:guest', 'uk', 'Привіт')],
    [('fixture:guest', 'en', 'Hello'), ('fixture:guest', 'uk', 'Привіт')],
    [('fixture:guide', 'en', 'Wrong'), ('fixture:guest', 'uk', 'Привіт')],
    [('fixture:guest', 'uk', 'Привіт'), ('fixture:guide', 'en', 'Hello')],
    [('fixture:guide', 'en', 'Hello')],
    [('fixture:guide', 'en', 'Hello'), ('fixture:guest', 'uk', 'Привіт'),
     ('fixture:guest', 'uk', 'Привіт')],
])
def test_wrong_actual_synthesis_routing_rejected(bad):
    expected = [('fixture:guide', 'en', 'Hello'), ('fixture:guest', 'uk', 'Привіт')]
    with pytest.raises(AssertionError, match='routing mismatch'):
        verify_synthesis_requests(bad, expected)


def _subtitle_lines(rate):
    return [dict(role='Guide', text='Так?', event_id='a', start_frame=0, end_frame=rate),
            dict(role='Guest', text='Так!', event_id='b', start_frame=rate*2, end_frame=rate*3)]


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('fault', ['valid', 'index', 'time-shift', 'zero-time', 'minute',
                                   'role', 'swap-payload', 'extra-text', 'extra-line',
                                   'timestamp-fraction', 'reverse-cue'])
def test_srt_integrity(rate, fault):
    lines = _subtitle_lines(rate)
    document = _srt_document(lines, rate)
    blocks = document.rstrip('\n').split('\n\n')
    rows = blocks[0].split('\n')
    if fault == 'index':
        rows[0] = '2'
    elif fault == 'time-shift':
        rows[1] = '00:00:00,001 --> 00:00:01,001'
    elif fault == 'zero-time':
        rows[1] = '00:00:00,000 --> 00:00:00,000'
    elif fault == 'minute':
        rows[1] = '00:60:00,000 --> 00:60:01,000'
    elif fault == 'role':
        rows[2] = 'Guest: Так?'
    elif fault == 'swap-payload':
        other = blocks[1].split('\n')
        rows[2], other[2] = other[2], rows[2]
        blocks[1] = '\n'.join(other)
    elif fault == 'extra-text':
        rows[2] += ' added'
    elif fault == 'extra-line':
        rows[2] += '\nextra'
    elif fault == 'timestamp-fraction':
        rows[1] = '00:00:00,00 --> 00:00:01,000'
    blocks[0] = '\n'.join(rows)
    if fault == 'reverse-cue':
        blocks.reverse()
    document = '\n\n'.join(blocks) + '\n'
    if fault == 'valid':
        verify_srt_cues(document, lines, rate)
    else:
        with pytest.raises(AssertionError):
            verify_srt_cues(document, lines, rate)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('offset', [0, 1, 7, 23, 97])
@pytest.mark.parametrize('duration', [1, 3, 17, 1000])
@pytest.mark.parametrize('hours', [0, 101])
def test_actual_srt_rounding(rate, offset, duration, hours):
    start = rate * 3600 * hours + offset
    lines = [dict(role='Гід', text='Мо́ва.', start_frame=start, end_frame=start+duration)]
    verify_srt_cues(_srt_document(lines, rate), lines, rate)


@pytest.mark.parametrize('text', ['literal\n00:00:01,000 --> 00:00:02,000',
                                  'a\r\nb', 'a\u2028b', 'a\u0085b', 'a --> b'])
def test_literal_srt_payload(text):
    lines = [dict(role='Гід', text=text, start_frame=0, end_frame=1)]
    verify_srt_cues(_srt_document(lines, 8000), lines, 8000)


def test_empty_srt_document():
    verify_srt_cues(_srt_document([], 8000), [], 8000)


@pytest.mark.parametrize('fault', ['valid', 'event-id', 'start', 'end', 'scene-id',
                                  'missing-scene', 'wrong-chapter', 'event-kind', 'event-count'])
def test_measured_subtitle_timeline(fault):
    timeline = dict(
        chapters=[dict(id='s1', start_frame=0, end_frame=16000),
                  dict(id='s2', start_frame=16000, end_frame=32000)],
        scenes=[dict(scene_id='s1', events=[dict(kind='line', event_id='a', start_frame=0, frames=8000)]),
                dict(scene_id='s2', events=[dict(kind='line', event_id='b', start_frame=0, frames=8000)])],
        lines=_subtitle_lines(8000))
    if fault == 'event-id':
        timeline['lines'][0]['event_id'] = 'b'
    elif fault == 'start':
        timeline['lines'][0]['start_frame'] = 1
    elif fault == 'end':
        timeline['lines'][0]['end_frame'] = 7999
    elif fault == 'scene-id':
        timeline['scenes'][0]['scene_id'] = 'wrong'
    elif fault == 'missing-scene':
        timeline['scenes'].pop()
    elif fault == 'wrong-chapter':
        timeline['scenes'][0]['events'][0]['frames'] = 16001
    elif fault == 'event-kind':
        timeline['scenes'][0]['events'][0]['kind'] = 'pause'
    elif fault == 'event-count':
        timeline['scenes'][0]['events'].clear()
    if fault == 'valid':
        verify_line_timing(timeline)
    else:
        with pytest.raises(AssertionError):
            verify_line_timing(timeline)

@pytest.mark.parametrize('fault', ['valid', 'role', 'swap-roles', 'text', 'missing', 'extra', 'short-expected-roles'])
def test_authored_caption_identity(fault):
    texts = ['Так?', 'Yes.']
    roles = ['Guide', 'Guest']
    lines = [dict(role=role, text=text) for role, text in zip(roles, texts)]
    if fault == 'role':
        lines[0]['role'] = 'Unknown'
    elif fault == 'swap-roles':
        lines[0]['role'], lines[1]['role'] = lines[1]['role'], lines[0]['role']
    elif fault == 'text':
        lines[0]['text'] += '!'
    elif fault == 'missing':
        lines.pop()
    elif fault == 'extra':
        lines.append(lines[0].copy())
    elif fault == 'short-expected-roles':
        roles.pop()
    if fault == 'valid':
        verify_caption_identity(lines, texts, roles)
    else:
        with pytest.raises(AssertionError):
            verify_caption_identity(lines, texts, roles)


@pytest.mark.parametrize('fault', ['valid', 'swapped', 'repeated', 'last-frame', 'master-frame',
                                   'truncated-both', 'wrong-width', 'wrong-rate', 'wrong-channels',
                                   'chapter-gap', 'chapter-overlap', 'short-inventory'])
def test_exact_chapter_pcm(tmp_path, fault):
    rate, count = 8000, 4101
    a, b = struct.pack('<hh', 101, -202) * count, struct.pack('<hh', -303, 404) * count
    master, first, second = a + b, a, b
    chapters = [dict(start_frame=0, end_frame=count), dict(start_frame=count, end_frame=2 * count)]
    width, channels, chapter_rate = 2, 2, rate
    if fault == 'swapped':
        first, second = b, a
    elif fault == 'repeated':
        second = a
    elif fault == 'last-frame':
        second = second[:-4] + bytes(4)
    elif fault == 'master-frame':
        master = master[:-4] + bytes(4)
    elif fault == 'wrong-width':
        width, first = 1, bytes(count * 2)
    elif fault == 'wrong-rate':
        chapter_rate = 16000
    elif fault == 'wrong-channels':
        channels, first = 1, bytes(count * 2)
    elif fault == 'chapter-gap':
        chapters[1]['start_frame'] += 1
    elif fault == 'chapter-overlap':
        chapters[1]['start_frame'] -= 1
    elif fault == 'short-inventory':
        chapters.pop()

    def write(name, pcm, *, sample_width=2, channel_count=2, sample_rate=rate):
        with wave.open(str(tmp_path / name), 'wb') as audio:
            audio.setparams((channel_count, sample_width, sample_rate, 0, 'NONE', 'not compressed'))
            audio.writeframes(pcm)

    write('master.wav', master)
    write('chapter-000001.wav', first, sample_width=width, channel_count=channels, sample_rate=chapter_rate)
    write('chapter-000002.wav', second)
    if fault == 'truncated-both':
        # Preserve headers, but remove a physical frame from both files.
        for name in ('master.wav', 'chapter-000002.wav'):
            path = tmp_path / name
            path.write_bytes(path.read_bytes()[:-4])
    if fault == 'valid':
        verify_chapter_pcm(tmp_path, chapters, rate)
    else:
        with pytest.raises(AssertionError):
            verify_chapter_pcm(tmp_path, chapters, rate)
