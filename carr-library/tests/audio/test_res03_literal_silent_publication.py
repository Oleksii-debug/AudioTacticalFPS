"""RES-03: retain silent literal pages and their exact publication targets.

The synthetic timeline follows the production renderer's line receipt shape.
The ZIP inspection cases exercise metadata/fragment integrity only, not MP3
codec validity, actual inference or reader interoperability.
"""
from hashlib import sha256
from zipfile import ZipFile, ZIP_STORED
import xml.etree.ElementTree as ET

import pytest

from carr_library.audio import daisy
from carr_library.audio.production import plan_narration
from carr_library.audio.publishing import XHTML, _parts, _segments, _text, inspect_epub


def check():
    pass


def fixture():
    source = 'Пе\u0301рша.\f\f \t\r\n\fLast.'
    plan = plan_narration(source, language='uk')
    cursor = 0
    chapters, lines, scenes = [], [], []
    for scene in plan.scenes:
        start = cursor
        events = []
        for event in scene.events:
            local = cursor - start
            # The renderer uses one silent PCM frame for empty/whitespace pieces.
            frames = 4800 if event.text.strip() else 1
            events.append({'event_id': event.id, 'kind': 'line', 'start_frame': local,
                           'frames': frames, 'sha256': 'a' * 64})
            lines.append({'role': event.role, 'text': event.text, 'start_frame': cursor,
                          'end_frame': cursor + frames, 'event_id': event.id,
                          'literal_narration': event.literal, 'source_start': event.source_start,
                          'source_end': event.source_end,
                          'timing': 'Measured line boundaries; word timings unavailable.'})
            cursor += frames
        chapters.append({'id': scene.id, 'title': scene.title, 'start_frame': start,
                         'end_frame': cursor, 'sample_rate': plan.sample_rate})
        scenes.append({'scene_id': scene.id, 'events': events})
    timeline = {'schema_version': plan.schema_version, 'sample_rate': plan.sample_rate,
                'source_sha256': plan.source_sha256, 'chapters': chapters, 'lines': lines, 'scenes': scenes}
    return plan, timeline


def test_exact_literal_pages_and_measured_silence():
    plan, timeline = fixture()
    chapters, segments, duration = _segments(plan, timeline)
    assert len(chapters) == len(segments) == 4
    assert [row['text'] for row in segments] == plan.original_script.split('\f')
    assert [row['end_frame'] - row['start_frame'] for row in segments] == [4800, 1, 1, 4800]
    assert [row['kind'] for row in segments] == ['line'] * 4
    for row in segments:
        assert plan.original_script[row['source_start']:row['source_end']] == row['text']
    assert duration == 9602 / plan.sample_rate
    assert plan.source_sha256 == sha256(plan.original_script.encode()).hexdigest()


@pytest.mark.parametrize('index', [1, 2])
@pytest.mark.parametrize('mutation', ['text', 'source_start', 'source_end', 'literal_narration', 'end_frame'])
def test_silent_interval_still_requires_exact_receipt(index, mutation):
    plan, timeline = fixture()
    row = timeline['lines'][index]
    value = row[mutation]
    row[mutation] = ('changed' if mutation == 'text' else
                     not value if mutation == 'literal_narration' else value + 1)
    with pytest.raises(ValueError, match='exact source text and sample bounds'):
        _segments(plan, timeline)


@pytest.mark.parametrize('value', ['', ' ', '\t\r\n'])
def test_structured_text_still_cannot_be_blank(value):
    with pytest.raises(ValueError, match='represented faithfully'):
        _text(value, 'Spoken line')


@pytest.mark.parametrize('value', ['\x00', '\ud800', '\uffff'])
def test_literal_empty_allowance_does_not_allow_invalid_xml(value):
    with pytest.raises(ValueError, match='represented faithfully'):
        _text(value, 'Spoken line', empty=True)


def package(tmp_path, kind, version, *, mutation=None):
    plan, timeline = fixture()
    audio = b'synthetic graph-test payload, not a decoded MP3'
    provenance = {
        'schema': ('resonance-epub/' if kind == 'epub' else 'resonance-daisy-2.02/') + str(version),
        'publication_id': '0' * 32,
        'created': '2026-01-01T00:00:00Z',
        'source': {'job_id': '1' * 64, 'project_sha256': '2' * 64,
                   'source_script_sha256': plan.source_sha256},
        'audio': {'identity': {'size': len(audio), 'sha256': sha256(audio).hexdigest()},
                  'media_type': 'audio/mpeg', 'codec': 'mp3', 'sample_rate': 48000,
                  'channels': 2, 'duration': 1.0},
    }
    if kind == 'epub':
        parts = _parts(plan, timeline, provenance, 'uk', '', check)
        name, audio_name, inspect = 'EPUB/content.xhtml', 'EPUB/audio/master.mp3', inspect_epub
    else:
        parts = daisy.parts(plan, timeline, provenance, 'uk', '', 'Synthetic publisher', check)
        name, audio_name, inspect = 'content.html', 'master.mp3', daisy.inspect_daisy
    # Keep whitespace and empty strings distinct in the serialized text.
    root = ET.fromstring(parts[name])
    ns = '{' + XHTML + '}'
    for i, original in enumerate(plan.original_script.split('\f'), 1):
        span = root.find('.//' + ns + 'span[@id="interval-' + str(i) + '"]')
        assert span is not None
        assert ''.join(span.itertext()) == original
    if mutation == 'missing':
        before = parts[name]
        parts[name] = before.replace(b'id="interval-2"', b'id="unbound-fragment"', 1)
        assert before != parts[name]
    elif mutation == 'whitespace':
        before = parts[name]
        # Replace only the interval's actual empty/whitespace span, without
        # changing the retained JSON provenance or the source page.
        start = before.index(b'id="interval-3"')
        end = before.index(b'</span>', start)
        parts[name] = before[:start] + b'id="interval-3">changed' + before[end:]
        assert before != parts[name]
    path = tmp_path / ('book.epub' if kind == 'epub' else 'book.zip')
    with ZipFile(path, 'w', compression=ZIP_STORED) as archive:
        if kind == 'epub':
            archive.writestr('mimetype', b'application/epub+zip')
        for member, raw in parts.items():
            archive.writestr(member, raw)
        archive.writestr(audio_name, audio)
    return path, inspect, plan


@pytest.mark.parametrize('kind', ['epub', 'daisy'])
@pytest.mark.parametrize('version', [1, 2])
def test_empty_and_whitespace_fragments_round_trip(tmp_path, kind, version):
    path, inspect, plan = package(tmp_path, kind, version)
    observed = inspect(path)
    assert observed['original_script'] == plan.original_script
    assert [row['text_sha256'] for row in observed['intervals']] == [
        sha256(text.encode()).hexdigest() for text in plan.original_script.split('\f')]


@pytest.mark.parametrize('kind', ['epub', 'daisy'])
@pytest.mark.parametrize('version', [1, 2])
@pytest.mark.parametrize('mutation', ['missing', 'whitespace'])
def test_missing_empty_target_or_changed_whitespace_is_rejected(tmp_path, kind, version, mutation):
    path, inspect, _ = package(tmp_path, kind, version, mutation=mutation)
    with pytest.raises(ValueError, match='interval|overlay|text'):
        inspect(path)
