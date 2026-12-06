"""EPUB 3 and DAISY 2.02 from the existing verified local audio renderer.

The package graph and validators are adapted from canonical PR152 (934b632),
without its alternate Studio/production/runtime stores. Only measured speech
line boundaries are synchronized; audio gaps remain explicitly untranscribed.
"""
from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import UUID, uuid4
import wave
import xml.etree.ElementTree as ET
from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

from . import ffmpeg as audio
from .jobs import (atomic_json, checked_directory, file_identity, project_lock,
                   publish_noreplace, read_json, regular_file, sha256_file,
                   verified_reader, _sync_directory)
from .models import ProductionPlan, Line, Marker, canonical, digest, number
from .paths import filename_component
from ..research.export_file import ExportDestination, capture_export_destination, write_binary_export

MAX_JSON_BYTES = 64 * 1024**2


class PublicationCancelled(InterruptedError):
    """The publication stopped before confirming a complete derivative."""



class _PublicationCompletion:
    """Retain an accepted receipt across outer guard/temporary-tree cleanup.

    The warning is an invocation result, never an extra saved receipt field.
    An owned native family remains a pending error with the same cleanup owner.
    """
    def __init__(self):
        self.receipt = None

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        if error is None:
            return False
        from .capture_types import AudioCleanupPending
        pending, todo, seen = None, [error], set()
        while todo:
            current = todo.pop()
            if id(current) in seen:
                continue
            seen.add(id(current))
            if isinstance(current, AudioCleanupPending):
                pending = current
                break
            todo.extend(item for item in (current.__cause__, current.__context__)
                        if item is not None)
        if pending is not None:
            if self.receipt is not None:
                pending.publication_receipt = dict(self.receipt)
                pending.cleanup_warning = (
                    'Publication is already complete; native cleanup still owns its resources. '
                    'Do not repeat or overwrite the export. Saved receipt: ' + self.receipt['id'])
                pending.args = (str(pending) + ' ' + pending.cleanup_warning,)
            if pending is not error:
                raise pending
            return False
        if self.receipt is None:
            return False
        if not isinstance(error, Exception):
            # Explicit interpreter/control signals stay signals, even though
            # the accepted publication itself cannot become an absent retry.
            error.publication_receipt = dict(self.receipt)
            return False
        self.receipt = dict(self.receipt, cleanup_warning=(
            'Publication is already complete and its exact receipt is saved; cleanup needs attention. '
            'Do not repeat or overwrite the export. Saved receipt: ' + self.receipt['id']))
        return True



# Names retained inside the adapted canonical format validators.
AudioCancelled = PublicationCancelled
regular = regular_file


def finite(value, label, minimum=-(2**53), maximum=2**53):
    return number(value, minimum, maximum, label)


def encode(value):
    raw = canonical(value).encode('utf-8')
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError('Publication metadata exceeds its bounded JSON budget.')
    return raw


def local_path(path, *, exists=True):
    selected = Path(path).absolute()
    checked_directory(selected.parent)
    filename_component(selected.name)
    if exists:
        regular_file(selected)
    return selected


XHTML = 'http://www.w3.org/1999/xhtml'
OPS = 'http://www.idpf.org/2007/ops'
OPF = 'http://www.idpf.org/2007/opf'
DC = 'http://purl.org/dc/elements/1.1/'
SMIL = 'http://www.w3.org/ns/SMIL'
CONTAINER = 'urn:oasis:names:tc:opendocument:xmlns:container'
METADATA = 'http://www.idpf.org/2013/metadata'
PROVENANCE = 'urn:resonance:epub:provenance:1'
NOTICE = ('Synchronization uses measured Studio speech-line durations, not word alignment. '
          'Other audio may have no textual transcription. Headings, role labels, source script '
          'and provenance are not narrated. MP3 encoding may add codec padding. '
          'Overlay times retain measured line boundaries rounded to six decimal places; '
          'this precision is not proof of sample, word or acoustic alignment. '
          'Source page boundaries appear as labels in the readable source; exact form feeds remain in JSON provenance. '
          'EPUBCheck, third-party reader interoperability, DAISY and Braille are not qualified by this export.')
CSS = ('.spoken,.source{white-space:pre-wrap} .role{font-weight:bold} '
       '.audio-interval{font-style:italic} .active-line{background:#fff2a6;color:#111;outline:2px solid #111} '
       'body{line-height:1.5} pre{white-space:pre-wrap;overflow-wrap:anywhere}').encode()
_HASH = re.compile(r'[0-9a-f]{64}')
MAX_XML_BYTES = 64 * 1024**2
MAX_XML_TOTAL = 128 * 1024**2
_INVALID_XML = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]')
_NAMES = {'mimetype', 'META-INF/container.xml', 'META-INF/metadata.xml', 'EPUB/package.opf',
          'EPUB/nav.xhtml', 'EPUB/content.xhtml', 'EPUB/source.xhtml', 'EPUB/overlay.smil',
          'EPUB/styles.css', 'EPUB/audio/master.mp3'}


def language_tag(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,7}', value):
        raise ValueError('Choose a language tag such as en, uk or und (undetermined).')
    return value


def _text(value, label, *, maximum=16_000_000, empty=False):
    if (not isinstance(value, str) or len(value) > maximum or _INVALID_XML.search(value)
            or (not empty and not value.strip())):
        raise ValueError(f'{label} cannot be represented faithfully in XML.')
    return value


def _json(raw):
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError('Duplicate publication metadata key.')
            result[key] = value
        return result
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite publication metadata.')))


def _clock(value):
    return f'{0.0 if value == 0 else value:.6f}s'


def _xml(element):
    # Literal carriage returns would be normalized by an XML reader. Character
    # references retain the exact source text, including CRLF scripts.
    return ET.tostring(element, encoding='utf-8', xml_declaration=True).replace(b'\r', b'&#13;')


def _element(parent, tag, value=None, **attributes):
    child = ET.SubElement(parent, tag, attributes)
    if value is not None:
        child.text = str(value)
    return child


def _html(title, language):
    root = ET.Element('html', {'xmlns': XHTML, 'xmlns:epub': OPS, 'lang': language, 'xml:lang': language})
    head = _element(root, 'head')
    _element(head, 'title', title)
    _element(head, 'meta', charset='utf-8')
    _element(head, 'link', rel='stylesheet', href='styles.css', type='text/css')
    return root, _element(root, 'body')


def _source_text(value):
    # Literal narration retains page separators in JSON provenance. XML 1.0
    # cannot contain form feed, so only its readable display uses a label.
    if not isinstance(value, str) or len(value) > 16 * 1024 * 1024:
        raise ValueError('Original script exceeds the publication text budget.')
    _text(value.replace('\f', ''), 'Original script', empty=True,
          maximum=16 * 1024 * 1024)
    return value


def _source_display(value):
    return _source_text(value).replace('\f', '\n[Source page boundary]\n')


def _integer(value, label, low=0, high=2**53):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(label + ' is outside its bounded integer range.')
    return value


def _segments(project, timeline, check=lambda: None):
    """Bind every measured sample interval to the current typed plan.

    This adapter replaces the donor's alternate Studio project schema. It uses
    our renderer's integer sample positions without re-parsing spoken text.
    """
    timeline_fields = {'schema_version', 'sample_rate', 'source_sha256', 'chapters', 'lines', 'scenes'}
    if isinstance(project, ProductionPlan) and project.schema_version == 4:
        timeline_fields.update(('audio_schema_version', 'markers'))
    if (not isinstance(project, ProductionPlan) or type(timeline) is not dict
            or set(timeline) != timeline_fields
            or type(timeline['schema_version']) is not int or timeline['schema_version'] != project.schema_version
            or type(timeline['sample_rate']) is not int or timeline['sample_rate'] != project.sample_rate
            or timeline['source_sha256'] != project.source_sha256):
        raise ValueError('The measured timeline does not belong to this typed plan and source script.')
    if project.schema_version == 4:
        if (type(timeline['audio_schema_version']) is not int
                or timeline['audio_schema_version'] != project.render_schema_version
                or type(timeline['markers']) is not list
                or len(timeline['markers']) != len(project.markers)):
            raise ValueError('The measured marker metadata differs from the current typed plan.')
        for expected, recorded in zip(project.markers, timeline['markers']):
            check()
            if Marker.from_dict(recorded) != expected:
                raise ValueError('The measured marker metadata differs from the current typed plan.')
    chapters, lines, scenes = timeline['chapters'], timeline['lines'], timeline['scenes']
    if (type(chapters) is not list or len(chapters) != len(project.scenes)
            or type(scenes) is not list or len(scenes) != len(project.scenes)
            or type(lines) is not list or len(lines) > 100000):
        raise ValueError('The measured chapter and line graph is incomplete.')
    expected_lines = 0
    for scene in project.scenes:
        check()
        for event in scene.events:
            check()
            expected_lines += isinstance(event, Line)
    if len(lines) != expected_lines:
        raise ValueError('Every scripted line requires one measured interval.')
    segments, chapter_rows, seen_events = [], [], set()
    cursor, line_index = 0, 0
    rate = project.sample_rate
    for index, (scene, chapter, measured) in enumerate(zip(project.scenes, chapters, scenes), 1):
        check()
        if (type(chapter) is not dict or set(chapter) != {'id', 'title', 'start_frame', 'end_frame', 'sample_rate'}
                or chapter['id'] != scene.id or chapter['title'] != scene.title
                or type(chapter['sample_rate']) is not int or chapter['sample_rate'] != rate
                or _integer(chapter['start_frame'], 'Chapter start') != cursor
                or _integer(chapter['end_frame'], 'Chapter end', 1, rate * 365 * 86400) <= cursor):
            raise ValueError('Measured chapters must cover the master in order with exact source titles.')
        scene_fields = {'scene_id', 'events'} | ({'clips', 'minimum_duration'} if project.render_schema_version >= 2 else set())
        if (type(measured) is not dict or set(measured) != scene_fields
                or measured['scene_id'] != scene.id or type(measured['events']) is not list
                or len(measured['events']) != len(scene.events)):
            raise ValueError('The scene event receipt is incomplete.')
        _text(scene.title, 'Chapter title', maximum=512)
        chapter_id = f'chapter-{index}'
        chapter_rows.append({'id': chapter_id, 'scene': scene.id, 'title': scene.title})
        local, spoken = 0, []
        for event, receipt in zip(scene.events, measured['events']):
            check()
            if event.id in seen_events:
                raise ValueError('Publication requires unambiguous event identities.')
            seen_events.add(event.id)
            event_fields = {'event_id', 'kind', 'start_frame', 'frames', 'sha256'}
            pause_frames = 0
            if isinstance(event, Line) and event.selected_take is not None:
                event_fields.add('selected_take')
            if isinstance(event, Line) and event.delivery is not None:
                event_fields.update(('delivery', 'pause_after_frames'))
                pause_frames = round(event.delivery.settings()[3] * rate)
            if isinstance(event, Line) and event.language is not None:
                event_fields.add('language')
            if (type(receipt) is not dict
                    or set(receipt) != event_fields
                    or receipt['event_id'] != event.id
                    or receipt['kind'] != type(event).__name__.lower()
                    or _integer(receipt['start_frame'], 'Event start') != local
                    or not isinstance(receipt['sha256'], str) or not _HASH.fullmatch(receipt['sha256'])):
                raise ValueError('A measured event differs from the source plan.')
            frames = _integer(receipt['frames'], 'Event frames', 1, rate * 365 * 86400)
            if cursor + local + frames + pause_frames > chapter['end_frame']:
                raise ValueError('An event exceeds its measured chapter.')
            if isinstance(event, Line):
                if event.language is not None and receipt['language'] != event.language:
                    raise ValueError('The measured line language differs from the typed plan.')
                if event.selected_take is not None:
                    take = receipt['selected_take']
                    if (type(take) is not dict or set(take) != {'asset', 'source_sha256'}
                            or take['asset'] != event.selected_take or not isinstance(take['source_sha256'], str)
                            or not _HASH.fullmatch(take['source_sha256'])):
                        raise ValueError('A measured dialogue take differs from its selected asset.')
                if event.delivery is not None and (
                        canonical(receipt['delivery']) != canonical(asdict(event.delivery))
                        or _integer(receipt['pause_after_frames'], 'Dialogue pause') != pause_frames):
                    raise ValueError('The measured line delivery or pause differs from the typed plan.')
                row = lines[line_index]
                line_index += 1
                if (type(row) is not dict
                        or set(row) != {'role', 'text', 'start_frame', 'end_frame', 'event_id',
                                       'literal_narration', 'source_start', 'source_end', 'timing'}
                        or row['event_id'] != event.id or row['role'] != event.role or row['text'] != event.text
                        or type(row['literal_narration']) is not bool or row['literal_narration'] != event.literal
                        or type(row['source_start']) is not type(event.source_start)
                        or type(row['source_end']) is not type(event.source_end)
                        or row['source_start'] != event.source_start or row['source_end'] != event.source_end
                        or _integer(row['start_frame'], 'Line start') != cursor + local
                        or _integer(row['end_frame'], 'Line end') != cursor + local + frames):
                    raise ValueError('A measured speech line differs from its exact source text and sample bounds.')
                # Literal source pages may be empty or whitespace-only; the
                # renderer retains their measured silent frame and exact text.
                _text(event.text, 'Spoken line', maximum=100000, empty=event.literal)
                spoken.append((event, cursor + local, cursor + local + frames))
            local += frames + pause_frames
        extent = local
        if project.render_schema_version >= 2:
            from .clip_audio import clip_window
            if (type(measured['clips']) is not list or len(measured['clips']) != len(scene.clips)
                    or type(measured['minimum_duration']) not in (int, float)
                    or measured['minimum_duration'] != scene.minimum_duration):
                raise ValueError('The measured clip graph differs from the source chapter.')
            extent = max(extent, round(scene.minimum_duration * rate))
            for clip, row in zip(scene.clips, measured['clips']):
                check()
                if (type(row) is not dict or set(row) != {'clip_id', 'asset', 'track', 'start_frame',
                        'frames', 'sha256', 'source_sha256', 'source_rate', 'source_frames',
                        'source_start', 'source_end', 'fade_in', 'fade_out'}
                        or row['clip_id'] != clip.id or row['asset'] != clip.asset or row['track'] != clip.track
                        or any(not isinstance(row[key], str) or not _HASH.fullmatch(row[key])
                               for key in ('sha256', 'source_sha256'))):
                    raise ValueError('A measured clip is not bound to the typed retained asset.')
                source_rate = _integer(row['source_rate'], 'Clip source rate', 8000, 192000)
                source_frames = _integer(row['source_frames'], 'Clip source frames', 1, source_rate * 365 * 86400)
                window = clip_window(clip, audio.WaveInfo(source_rate, 2, source_frames, 0, source_frames * 4), rate)
                expected = {'start_frame': window.start_frame, 'frames': window.frames,
                    'source_start': window.source_start, 'source_end': window.source_end,
                    'fade_in': window.fade_in, 'fade_out': window.fade_out}
                if any(type(row[key]) is not int or row[key] != expected[key] for key in expected):
                    raise ValueError('A measured clip changed its trim, timing or fades.')
                extent = max(extent, window.start_frame + window.frames)
        if cursor + max(1, extent) != chapter['end_frame']:
            raise ValueError('The measured events and clips do not cover the chapter.')
        segment_cursor = cursor

        def append(kind, begin, finish, event=None):
            if finish <= begin:
                return
            segment = {'id': f'interval-{len(segments) + 1}', 'chapter': chapter_id,
                'kind': kind, 'start': round(begin / rate, 6), 'end': round(finish / rate, 6),
                'start_frame': begin, 'end_frame': finish, 'sample_rate': rate,
                'text': event.text if event is not None else 'Audio interval without a scripted line.',
                'role': event.role if event is not None else None,
                'line': event.id if event is not None else None, 'scene': scene.id,
                'source_ref': '',
                'source_start': event.source_start if event is not None else None,
                'source_end': event.source_end if event is not None else None,
                'measured_start': begin / rate if event is not None else None,
                'measured_end': finish / rate if event is not None else None}
            if segment['end'] <= segment['start']:
                raise ValueError('A sample interval disappears at publication clock precision.')
            segments.append(segment)

        for event, begin, end in spoken:
            check()
            append('audio-interval', segment_cursor, begin)
            append('line', begin, end, event)
            segment_cursor = end
        check()
        append('audio-interval', segment_cursor, chapter['end_frame'])
        cursor = chapter['end_frame']
    check()
    if not segments or line_index != len(lines):
        raise ValueError('Measured publication intervals are incomplete.')
    return chapter_rows, segments, cursor / rate



def _safe_xhtml(root, *, names):
    allowed = {'html': {'lang', '{http://www.w3.org/XML/1998/namespace}lang'},
        'head': set(), 'title': set(), 'meta': {'charset'},
        'link': {'rel', 'href', 'type'}, 'body': set(), 'h1': set(), 'h2': set(),
        'section': {'id', '{' + OPS + '}type'}, 'p': {'class'}, 'span': {'class', 'id'},
        'pre': {'id', 'class'}, 'nav': {'id', '{' + OPS + '}type'},
        'ol': set(), 'li': set(), 'a': {'href'}}
    ns = '{' + XHTML + '}'
    if root.tag != ns + 'html':
        raise ValueError('Publication requires bounded XHTML documents.')
    for node in root.iter():
        local = node.tag.removeprefix(ns)
        if node.tag != ns + local or local not in allowed or not set(node.attrib) <= allowed[local]:
            raise ValueError('Publication contains active or unsupported XHTML content.')
        if 'href' in node.attrib and node.get('href').split('#', 1)[0] not in names:
            raise ValueError('Publication points outside its packaged documents.')


def _epub_v2_source(source, provenance, check):
    """Bind the complete readable source page, not just its first pre element."""
    ns = '{' + XHTML + '}'
    label = 'Original script and provenance'
    message = 'EPUB source binding differs from its exact readable provenance.'

    def clean(node):
        return not (node.text or '').strip() and not (node.tail or '').strip()

    def leaf(node, tag, attributes, value):
        return (node.tag == ns + tag and node.attrib == attributes and not len(node)
                and (node.text or '') == value and not (node.tail or '').strip())

    check()
    if len(source) != 2 or not clean(source):
        raise ValueError(message)
    head, body = source
    if (head.tag != ns + 'head' or head.attrib or not clean(head) or len(head) != 3
            or not leaf(head[0], 'title', {}, label)
            or not leaf(head[1], 'meta', {'charset': 'utf-8'}, '')
            or not leaf(head[2], 'link', {'rel': 'stylesheet', 'href': 'styles.css', 'type': 'text/css'}, '')):
        raise ValueError(message)
    check()
    proof = provenance['source']
    description = 'Source job: ' + proof['job_id'] + '; project fingerprint: ' + proof['project_sha256']
    if (body.tag != ns + 'body' or body.attrib or not clean(body) or len(body) != 4
            or not leaf(body[0], 'h1', {}, label)
            or not leaf(body[1], 'p', {}, provenance['timing_notice'])
            or not leaf(body[2], 'p', {}, description)
            or not leaf(body[3], 'pre', {'class': 'source', 'id': 'original-script'},
                        _source_display(provenance['original_script']))):
        raise ValueError(message)
    check()


def _epub_v2_content(content, nav, intervals, provenance, check):
    """Reject unmeasured readable text and role changes in our v2 presentation."""
    ns = '{' + XHTML + '}'
    epub_type = '{' + OPS + '}type'
    def clean(node):
        return not (node.text or '').strip() and not (node.tail or '').strip()

    def leaf(node, tag, attributes, value):
        return (node.tag == ns + tag and node.attrib == attributes and not len(node)
                and node.text == value and not (node.tail or '').strip())

    groups = []
    for row in intervals:
        check()
        if not groups or groups[-1][0] != row['chapter']:
            groups.append((row['chapter'], []))
        groups[-1][1].append(row)

    body = content.find(ns + 'body')
    if (len(body) != len(groups) + 2 or not clean(body)
            or not isinstance(provenance.get('timing_notice'), str)
            or not provenance['timing_notice'].strip()
            or not leaf(body[0], 'h1', {}, body[0].text)
            or not (body[0].text or '').strip()
            or not leaf(body[1], 'p', {}, provenance['timing_notice'])):
        raise ValueError('EPUB content binding differs from its title or timing notice.')
    titles = []
    for section, (chapter, rows) in zip(list(body)[2:], groups):
        check()
        if (section.tag != ns + 'section'
                or section.attrib != {'id': chapter, epub_type: 'chapter'}
                or len(section) != len(rows) + 1 or not clean(section)
                or not leaf(section[0], 'h2', {}, section[0].text)
                or not (section[0].text or '').strip()):
            raise ValueError('EPUB content binding differs from its chapter heading or intervals.')
        titles.append(section[0].text)
        for paragraph, row in zip(list(section)[1:], rows):
            check()
            role, kind = row.get('role'), row.get('kind')
            if (kind not in ('line', 'audio-interval')
                    or (kind == 'line' and not isinstance(role, str))
                    or (kind == 'audio-interval' and role is not None)
                    or paragraph.tag != ns + 'p'
                    or paragraph.attrib != {'class': 'spoken' if kind == 'line' else 'audio-interval'}
                    or len(paragraph) != (2 if role is not None else 1)
                    or not clean(paragraph)):
                raise ValueError('EPUB content binding differs from its measured paragraph.')
            if role is not None:
                label = paragraph[0]
                if not leaf(label, 'span', {'class': 'role'}, role + ':'):
                    raise ValueError('EPUB content binding differs from its declared role.')
            span = paragraph[-1]
            if (span.tag != ns + 'span' or span.attrib != {'id': row['id']}
                    or len(span) or (span.tail or '').strip()):
                raise ValueError('EPUB content binding differs from its measured text span.')
    nav_body = nav.find(ns + 'body')
    navigation = nav_body.find(ns + 'nav')
    if (len(nav_body) != 1 or not clean(nav_body) or not clean(navigation)
            or navigation.attrib != {'id': 'toc', epub_type: 'toc'}
            or len(navigation) != 2 or not leaf(navigation[0], 'h1', {}, 'Contents')
            or navigation[1].tag != ns + 'ol' or navigation[1].attrib
            or not clean(navigation[1])):
        raise ValueError('EPUB content binding differs from its navigation structure.')
    titles.append('Original script and provenance')
    for item, title in zip(navigation[1], titles):
        check()
        link = item[0]
        if (item.attrib or not clean(item)
                or not leaf(link, 'a', {'href': link.get('href')}, title)):
            raise ValueError('EPUB content binding differs from its navigation label.')
    check()


def _epub_v2_structure(content, overlay, nav, intervals, provenance, check):
    """Bind the generated chapter hierarchy to measured intervals and navigation.

    This validates the publisher's own v2 profile, not arbitrary EPUBs.
    Retain the documented v1 clock-only compatibility path.
    """
    ns, smil = '{' + XHTML + '}', '{' + SMIL + '}'
    epub_type, textref = '{' + OPS + '}type', '{' + OPS + '}textref'
    groups = []
    for row in intervals:
        check()
        chapter, ident = row['chapter'], row['id']
        if not groups or groups[-1][0] != chapter:
            if chapter != f'chapter-{len(groups) + 1}':
                raise ValueError('EPUB chapter structure differs from measured chapter order.')
            groups.append((chapter, []))
        groups[-1][1].append(ident)
    chapters = [chapter for chapter, _ in groups]
    bodies = content.findall(ns + 'body')
    if len(bodies) != 1:
        raise ValueError('EPUB chapter structure requires one content body.')
    sections = bodies[0].findall(ns + 'section')
    if ([section.get('id') for section in sections] != chapters
            or len(list(content.iter(ns + 'section'))) != len(sections)):
        raise ValueError('EPUB chapter structure differs from measured chapter order.')
    for section, (_, identifiers) in zip(sections, groups):
        check()
        actual = []
        for span in section.iter(ns + 'span'):
            check()
            if span.get('id') is not None:
                actual.append(span.get('id'))
        if section.get(epub_type) != 'chapter' or actual != identifiers:
            raise ValueError('EPUB chapter structure differs from its measured text intervals.')
    bodies = list(overlay)
    if (len(bodies) != 1 or bodies[0].tag != smil + 'body'
            or bodies[0].get(textref) != 'content.xhtml'):
        raise ValueError('EPUB overlay structure requires its exact content body.')
    sequences = list(bodies[0])
    if len(sequences) != len(groups):
        raise ValueError('EPUB overlay structure differs from measured chapters.')
    for sequence, (chapter, identifiers) in zip(sequences, groups):
        check()
        if (sequence.tag != smil + 'seq' or sequence.get('id') != 'seq-' + chapter
                or sequence.get(textref) != 'content.xhtml#' + chapter
                or sequence.get(epub_type) != 'chapter' or len(sequence) != len(identifiers)):
            raise ValueError('EPUB overlay structure differs from its measured chapter.')
        for par, ident in zip(sequence, identifiers):
            check()
            if par.tag != smil + 'par' or par.get('id') != 'par-' + ident:
                raise ValueError('EPUB overlay structure differs from its measured intervals.')
    bodies = nav.findall(ns + 'body')
    navigation = list(nav.iter(ns + 'nav'))
    if (len(bodies) != 1 or len(navigation) != 1
            or navigation[0] not in list(bodies[0])
            or navigation[0].get(epub_type) != 'toc'):
        raise ValueError('EPUB navigation structure requires its table of contents.')
    lists = navigation[0].findall(ns + 'ol')
    if len(lists) != 1:
        raise ValueError('EPUB navigation structure requires one ordered chapter list.')
    expected = ['content.xhtml#' + chapter for chapter in chapters] + ['source.xhtml']
    if len(lists[0]) != len(expected):
        raise ValueError('EPUB navigation structure differs from measured chapters.')
    for item, href in zip(lists[0], expected):
        check()
        if (item.tag != ns + 'li' or len(item) != 1 or item[0].tag != ns + 'a'
                or item[0].get('href') != href or not ''.join(item[0].itertext()).strip()):
            raise ValueError('EPUB navigation structure differs from its ordered chapters.')
    if len(list(nav.iter(ns + 'a'))) != len(expected):
        raise ValueError('EPUB navigation structure contains unexpected links.')
    _epub_v2_content(content, nav, intervals, provenance, check)
    check()


def _epub_v2_package(container, package, content, nav, source, provenance, check):
    """Check the generated v2 package's identity, reading order and public metadata."""
    opf, dc, ns, ocf = ('{' + uri + '}' for uri in (OPF, DC, XHTML, CONTAINER))
    xml_lang = '{http://www.w3.org/XML/1998/namespace}lang'
    message = 'EPUB package binding differs from its generated publication graph.'

    def clean(node):
        return not (node.text or '').strip() and not (node.tail or '').strip()

    def leaf(node, tag, attributes, value=''):
        return (node.tag == tag and node.attrib == attributes and not len(node)
                and (node.text or '') == value and not (node.tail or '').strip())

    check()
    if (container.tag != ocf + 'container' or container.attrib != {'version': '1.0'}
            or not clean(container) or len(container) != 1):
        raise ValueError(message)
    roots = container[0]
    if (roots.tag != ocf + 'rootfiles' or roots.attrib or not clean(roots) or len(roots) != 1
            or not leaf(roots[0], ocf + 'rootfile', {'full-path': 'EPUB/package.opf',
                         'media-type': 'application/oebps-package+xml'})):
        raise ValueError(message)
    if (package.tag != opf + 'package' or package.attrib != {'version': '3.0',
            'unique-identifier': 'publication-id', 'prefix': 'schema: http://schema.org/'}
            or not clean(package) or len(package) != 3):
        raise ValueError(message)
    metadata, manifest, spine = package
    if any(node.tag != opf + tag or node.attrib or not clean(node)
           for node, tag in zip(package, ('metadata', 'manifest', 'spine'))):
        raise ValueError(message)
    title_node = content.find(ns + 'body/' + ns + 'h1')
    language_node = metadata.find(dc + 'language')
    if title_node is None or language_node is None:
        raise ValueError(message)
    title, language = title_node.text, language_node.text
    language_tag(language)
    if not isinstance(title, str) or not title.strip() or len(title) > 512:
        raise ValueError(message)
    for document, heading in ((content, title), (nav, 'Contents — ' + title),
                              (source, 'Original script and provenance')):
        check()
        if (document.tag != ns + 'html' or document.attrib != {'lang': language, xml_lang: language}
                or not clean(document) or len(document) != 2):
            raise ValueError(message)
        head, body = document
        if (head.tag != ns + 'head' or head.attrib or not clean(head) or len(head) != 3
                or not leaf(head[0], ns + 'title', {}, heading)
                or not leaf(head[1], ns + 'meta', {'charset': 'utf-8'})
                or not leaf(head[2], ns + 'link', {'rel': 'stylesheet', 'href': 'styles.css', 'type': 'text/css'})
                or body.tag != ns + 'body' or body.attrib or not clean(body)):
            raise ValueError(message)
    identity = provenance.get('publication_id')
    if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{32}', identity):
        raise ValueError(message)
    expected = [(dc + 'identifier', {'id': 'publication-id'}, 'urn:uuid:' + str(UUID(hex=identity))),
                (dc + 'title', {}, title), (dc + 'language', {}, language),
                (dc + 'source', {}, 'urn:sha256:' + provenance['source']['project_sha256']),
                (opf + 'meta', {'property': 'dcterms:modified'}, provenance['created']),
                (opf + 'meta', {'property': 'media:duration'}, _clock(provenance['duration'])),
                (opf + 'meta', {'property': 'media:duration', 'refines': '#overlay'}, _clock(provenance['duration'])),
                (opf + 'meta', {'property': 'media:active-class'}, 'active-line'),
                (opf + 'meta', {'property': 'schema:accessMode'}, 'textual'),
                (opf + 'meta', {'property': 'schema:accessMode'}, 'auditory'),
                (opf + 'meta', {'property': 'schema:accessibilityFeature'}, 'tableOfContents'),
                (opf + 'meta', {'property': 'schema:accessibilityFeature'}, 'structuralNavigation'),
                (opf + 'meta', {'property': 'schema:accessibilityHazard'}, 'unknown'),
                (opf + 'meta', {'property': 'schema:accessibilitySummary'}, provenance['timing_notice'])]
    if any(row['kind'] == 'line' for row in provenance['intervals']):
        expected.append((opf + 'meta', {'property': 'schema:accessibilityFeature'}, 'synchronizedAudioText'))
    # Legacy v2 does not independently record creator; validate its shape, not authenticity.
    creators = metadata.findall(dc + 'creator')
    if creators:
        creator = creators[0].text
        if len(creators) != 1 or not isinstance(creator, str) or not creator or len(creator) > 512:
            raise ValueError(message)
        expected.append((dc + 'creator', {}, creator))
    if len(metadata) != len(expected):
        raise ValueError(message)
    for node in metadata:
        check()
        for index, (tag, attributes, value) in enumerate(expected):
            if leaf(node, tag, attributes, value):
                expected.pop(index)
                break
        else:
            raise ValueError(message)
    members = (
        ('nav', 'nav.xhtml', 'application/xhtml+xml', {'properties': 'nav'}),
        ('content', 'content.xhtml', 'application/xhtml+xml', {'media-overlay': 'overlay'}),
        ('source', 'source.xhtml', 'application/xhtml+xml', {}),
        ('overlay', 'overlay.smil', 'application/smil+xml', {}),
        ('style', 'styles.css', 'text/css', {}),
        ('audio', 'audio/master.mp3', 'audio/mpeg', {}))
    remaining = {identity: {'id': identity, 'href': href, 'media-type': media, **extra}
                 for identity, href, media, extra in members}
    if len(manifest) != len(remaining):
        raise ValueError(message)
    for node in manifest:
        check()
        attrs = remaining.pop(node.get('id'), None)
        if attrs is None or not leaf(node, opf + 'item', attrs):
            raise ValueError(message)
    if (len(spine) != 2 or not leaf(spine[0], opf + 'itemref', {'idref': 'content'})
            or not leaf(spine[1], opf + 'itemref', {'idref': 'source', 'linear': 'no'})):
        raise ValueError(message)
    check()


def _epub_v2_metadata(metadata, node, provenance, check):
    """Bind the unique passive provenance envelope and its exact audio size."""
    check()
    if (metadata.tag != '{' + METADATA + '}metadata' or metadata.attrib
            or (metadata.text or '').strip() or (metadata.tail or '').strip()
            or len(metadata) != 1 or metadata[0] is not node
            or node.tag != '{' + PROVENANCE + '}provenance'
            or node.attrib != {'format': 'application/json'} or len(node)
            or (node.tail or '').strip()):
        raise ValueError('EPUB provenance envelope differs from the local package profile.')
    identity = provenance.get('audio', {}).get('identity')
    if type(identity) is not dict or type(identity.get('size')) is not int:
        raise ValueError('EPUB audio identity requires an exact integer byte size.')
    check()


def _sample_provenance(provenance):
    if not str(provenance.get('schema', '')).endswith('/2'):
        return  # Canonical v1 packages keep their documented clock-only proof.
    intervals = provenance.get('intervals')
    if type(intervals) is not list or not 1 <= len(intervals) <= 201000:
        raise ValueError('Publication has an invalid sample-interval inventory.')
    cursor, sample_rate = 0, None
    for row in intervals:
        if type(row) is not dict:
            raise ValueError('Publication interval is invalid.')
        rate = _integer(row.get('sample_rate'), 'Publication sample rate', 8000, 192000)
        start = _integer(row.get('start_frame'), 'Publication interval start')
        end = _integer(row.get('end_frame'), 'Publication interval end', 1, rate * 365 * 86400)
        if (start != cursor or end <= start or sample_rate not in (None, rate)
                or finite(row.get('start'), 'Publication start', 0, 365 * 86400) != round(start / rate, 6)
                or finite(row.get('end'), 'Publication end', 0, 365 * 86400) != round(end / rate, 6)):
            raise ValueError('Publication clocks differ from their exact measured sample bounds.')
        cursor, sample_rate = end, rate
    if finite(provenance.get('duration'), 'Publication duration', 0, 365 * 86400) != cursor / sample_rate:
        raise ValueError('Publication duration differs from its measured samples.')


def _parts(project, timeline, provenance, language, creator, check):
    chapters, segments, duration = _segments(project, timeline, check)
    _text(project.title, 'Publication title', maximum=512)
    _source_text(project.original_script)
    roles = {role.name: _text(role.name, 'Role name', maximum=256) for role in project.roles}
    content, body = _html(project.title, language)
    _element(body, 'h1', project.title)
    _element(body, 'p', NOTICE)
    overlay = ET.Element('smil', {'xmlns': SMIL, 'xmlns:epub': OPS, 'version': '3.0'})
    overlay_body = _element(overlay, 'body', **{'epub:textref': 'content.xhtml'})
    nav, nav_body = _html('Contents — ' + project.title, language)
    navigation = _element(nav_body, 'nav', **{'epub:type': 'toc', 'id': 'toc'})
    _element(navigation, 'h1', 'Contents')
    listing = _element(navigation, 'ol')
    grouped = {chapter['id']: [] for chapter in chapters}
    for segment in segments:
        grouped[segment['chapter']].append(segment)
    for chapter in chapters:
        check()
        section = _element(body, 'section', id=chapter['id'], **{'epub:type': 'chapter'})
        _element(section, 'h2', chapter['title'])
        _element(_element(listing, 'li'), 'a', chapter['title'], href='content.xhtml#' + chapter['id'])
        sequence = _element(overlay_body, 'seq', id='seq-' + chapter['id'],
                            **{'epub:textref': 'content.xhtml#' + chapter['id'], 'epub:type': 'chapter'})
        for segment in grouped[chapter['id']]:
            check()
            paragraph = _element(section, 'p', **{'class': 'spoken' if segment['kind'] == 'line' else 'audio-interval'})
            if segment['role'] is not None:
                role = _element(paragraph, 'span', roles[segment['role']] + ':', **{'class': 'role'})
                role.tail = ' '
            _element(paragraph, 'span', segment['text'], id=segment['id'])
            par = _element(sequence, 'par', id='par-' + segment['id'])
            _element(par, 'text', src='content.xhtml#' + segment['id'])
            _element(par, 'audio', src='audio/master.mp3', clipBegin=_clock(segment['start']), clipEnd=_clock(segment['end']))
    _element(_element(listing, 'li'), 'a', 'Original script and provenance', href='source.xhtml')
    source, source_body = _html('Original script and provenance', language)
    _element(source_body, 'h1', 'Original script and provenance')
    _element(source_body, 'p', NOTICE)
    _element(source_body, 'p', 'Source job: ' + provenance['source']['job_id'] +
             '; project fingerprint: ' + provenance['source']['project_sha256'])
    _element(source_body, 'pre', _source_display(project.original_script), **{'class': 'source', 'id': 'original-script'})

    package = ET.Element('package', {'xmlns': OPF, 'version': '3.0', 'unique-identifier': 'publication-id',
        'prefix': 'schema: http://schema.org/'})
    metadata = _element(package, 'metadata', **{'xmlns:dc': DC})
    _element(metadata, 'dc:identifier', 'urn:uuid:' + str(UUID(hex=provenance['publication_id'])), id='publication-id')
    _element(metadata, 'dc:title', project.title)
    _element(metadata, 'dc:language', language)
    if creator:
        _element(metadata, 'dc:creator', creator)
    _element(metadata, 'dc:source', 'urn:sha256:' + provenance['source']['project_sha256'])
    _element(metadata, 'meta', provenance['created'], property='dcterms:modified')
    _element(metadata, 'meta', _clock(duration), property='media:duration')
    _element(metadata, 'meta', _clock(duration), property='media:duration', refines='#overlay')
    _element(metadata, 'meta', 'active-line', property='media:active-class')
    for mode in ('textual', 'auditory'):
        _element(metadata, 'meta', mode, property='schema:accessMode')
    features = ['tableOfContents', 'structuralNavigation']
    if any(segment['kind'] == 'line' for segment in segments):
        features.append('synchronizedAudioText')
    for feature in features:
        _element(metadata, 'meta', feature, property='schema:accessibilityFeature')
    _element(metadata, 'meta', 'unknown', property='schema:accessibilityHazard')
    _element(metadata, 'meta', NOTICE, property='schema:accessibilitySummary')
    manifest = _element(package, 'manifest')
    for identity, href, media, extra in (
        ('nav', 'nav.xhtml', 'application/xhtml+xml', {'properties': 'nav'}),
        ('content', 'content.xhtml', 'application/xhtml+xml', {'media-overlay': 'overlay'}),
        ('source', 'source.xhtml', 'application/xhtml+xml', {}),
        ('overlay', 'overlay.smil', 'application/smil+xml', {}),
        ('style', 'styles.css', 'text/css', {}),
        ('audio', 'audio/master.mp3', 'audio/mpeg', {})):
        _element(manifest, 'item', id=identity, href=href, **{'media-type': media, **extra})
    spine = _element(package, 'spine')
    _element(spine, 'itemref', idref='content')
    _element(spine, 'itemref', idref='source', linear='no')
    container = ET.Element('container', {'xmlns': CONTAINER, 'version': '1.0'})
    _element(_element(container, 'rootfiles'), 'rootfile',
             **{'full-path': 'EPUB/package.opf', 'media-type': 'application/oebps-package+xml'})
    provenance.update(original_script=project.original_script,
        roles=[{'id': role.name, 'name': role.name, 'language': role.language} for role in project.roles],
        intervals=[{key: value for key, value in segment.items() if key != 'text'} |
                   {'text_sha256': sha256(segment['text'].encode()).hexdigest()} for segment in segments],
        duration=duration, timing_notice=NOTICE)
    metadata_document = ET.Element('metadata', {'xmlns': METADATA, 'xmlns:r': PROVENANCE})
    _element(metadata_document, 'r:provenance', encode(provenance).decode('utf-8'), format='application/json')
    return {'META-INF/container.xml': _xml(container), 'META-INF/metadata.xml': _xml(metadata_document),
            'EPUB/package.opf': _xml(package), 'EPUB/nav.xhtml': _xml(nav),
            'EPUB/content.xhtml': _xml(content), 'EPUB/source.xhtml': _xml(source),
            'EPUB/overlay.smil': _xml(overlay), 'EPUB/styles.css': CSS}


def _inspect_epub(path, *, cancelled=lambda: False, max_bytes=32 * 1024**3):
    """Verify our bounded package graph; this is not a substitute for EPUBCheck."""
    def check():
        if cancelled():
            raise AudioCancelled('EPUB verification cancelled.')
    path = local_path(path, exists=True)
    if regular(path).st_size > max_bytes:
        raise ValueError('EPUB exceeds the verification budget.')
    with ZipFile(path) as archive:
        infos = archive.infolist()
        if (len(infos) != len(_NAMES) or {item.filename for item in infos} != _NAMES
                or infos[0].filename != 'mimetype' or infos[0].compress_type != ZIP_STORED
                or infos[0].header_offset != 0 or infos[0].extra or any(item.flag_bits & 1 for item in infos)
                or sum(item.file_size for item in infos) > max_bytes
                or any(item.is_dir() or stat.S_ISLNK(item.external_attr >> 16)
                       or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED) for item in infos)):
            raise ValueError('Unexpected EPUB container graph or size.')
        if archive.getinfo('mimetype').file_size != 20 or archive.read('mimetype') != b'application/epub+zip':
            raise ValueError('Invalid EPUB mimetype member.')
        xml_total = 0
        def document(name):
            nonlocal xml_total
            check()
            if archive.getinfo(name).file_size > MAX_XML_BYTES:
                raise ValueError('EPUB XML exceeds its metadata budget.')
            chunks = []
            with archive.open(name) as stream:
                while block := stream.read(1024 * 1024):
                    check(); xml_total += len(block)
                    if xml_total > MAX_XML_TOTAL:
                        raise ValueError('EPUB XML exceeds its total metadata budget.')
                    chunks.append(block)
            raw = b''.join(chunks)
            if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
                raise ValueError('EPUB metadata must not contain entity declarations.')
            try:
                return SafeET.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
            except (DefusedXmlException, ET.ParseError) as exc:
                raise ValueError('EPUB metadata must be bounded XML without DTDs or entities.') from exc
        metadata = document('META-INF/metadata.xml')
        node = metadata.find('{' + PROVENANCE + '}provenance')
        if node is None or node.get('format') != 'application/json':
            raise ValueError('Missing derivative provenance.')
        provenance = _json((node.text or '').encode('utf-8'))
        if provenance.get('schema') not in ('resonance-epub/1', 'resonance-epub/2'):
            raise ValueError('Unsupported EPUB provenance.')
        if provenance['schema'] == 'resonance-epub/2':
            _epub_v2_metadata(metadata, node, provenance, check)
        _sample_provenance(provenance)
        script = _source_text(provenance.get('original_script'))
        if sha256(script.encode('utf-8')).hexdigest() != provenance.get('source', {}).get('source_script_sha256'):
            raise ValueError('The original script differs from its recorded source hash.')
        if archive.getinfo('EPUB/styles.css').file_size != len(CSS) or archive.read('EPUB/styles.css') != CSS:
            raise ValueError('Unexpected EPUB stylesheet; external resources are not accepted.')
        container = document('META-INF/container.xml')
        roots = container.findall('.//{' + CONTAINER + '}rootfile')
        if len(roots) != 1 or roots[0].get('full-path') != 'EPUB/package.opf':
            raise ValueError('Invalid EPUB root document.')
        package = document('EPUB/package.opf')
        items = package.findall('{' + OPF + '}manifest/{' + OPF + '}item')
        manifest = {item.get('id'): item for item in items}
        if (set(manifest) != {'nav','content','source','overlay','style','audio'} or len(items) != 6
                or manifest['content'].get('media-overlay') != 'overlay'
                or manifest['overlay'].get('media-type') != 'application/smil+xml'
                or manifest['audio'].get('media-type') != 'audio/mpeg'
                or manifest['nav'].get('properties') != 'nav'
                or any('EPUB/' + item.get('href', '') not in _NAMES for item in items)):
            raise ValueError('Invalid EPUB manifest bindings.')
        expected_members = {'nav': ('nav.xhtml', 'application/xhtml+xml'),
            'content': ('content.xhtml', 'application/xhtml+xml'),
            'source': ('source.xhtml', 'application/xhtml+xml'),
            'overlay': ('overlay.smil', 'application/smil+xml'),
            'style': ('styles.css', 'text/css'), 'audio': ('audio/master.mp3', 'audio/mpeg')}
        if (package.get('version') != '3.0' or any(
                (manifest[key].get('href'), manifest[key].get('media-type')) != expected
                for key, expected in expected_members.items())
                or [node.get('idref') for node in package.findall('{' + OPF + '}spine/{' + OPF + '}itemref')]
                    != ['content', 'source']):
            raise ValueError('The EPUB manifest or reading order differs from its local package graph.')
        content = document('EPUB/content.xhtml')
        _safe_xhtml(content, names={'styles.css'})
        ids = [node.get('id') for node in content.iter() if node.get('id')]
        if len(ids) != len(set(ids)):
            raise ValueError('Duplicate XHTML fragment identifier.')
        text_nodes = {node.get('id'): ''.join(node.itertext()) for node in content.iter() if node.get('id')}
        source = document('EPUB/source.xhtml')
        _safe_xhtml(source, names={'styles.css'})
        original = source.find('.//{' + XHTML + '}pre')
        if original is None or ''.join(original.itertext()) != _source_display(provenance.get('original_script')):
            raise ValueError('The readable source script differs from exact derivative provenance.')
        overlay = document('EPUB/overlay.smil')
        smil_allowed = {'smil': {'version'}, 'body': {'{' + OPS + '}textref'},
            'seq': {'id', '{' + OPS + '}textref', '{' + OPS + '}type'}, 'par': {'id'},
            'text': {'src'}, 'audio': {'src', 'clipBegin', 'clipEnd'}}
        if overlay.tag != '{' + SMIL + '}smil' or overlay.get('version') != '3.0':
            raise ValueError('Invalid EPUB media-overlay root.')
        for node in overlay.iter():
            tag = node.tag.removeprefix('{' + SMIL + '}')
            if (node.tag != '{' + SMIL + '}' + tag or tag not in smil_allowed
                    or not set(node.attrib) <= smil_allowed[tag]):
                raise ValueError('EPUB overlay contains unsupported or active elements.')

        pars = overlay.findall('.//{' + SMIL + '}par')
        intervals = provenance.get('intervals')
        if not isinstance(intervals, list) or len(pars) != len(intervals) or not pars:
            raise ValueError('The EPUB media overlay graph is incomplete.')
        cursor = 0.0
        for par, expected in zip(pars, intervals):
            check()
            text_node, audio = par.find('{' + SMIL + '}text'), par.find('{' + SMIL + '}audio')
            if (text_node is None or audio is None or len(par) != 2
                    or text_node.get('src') != 'content.xhtml#' + expected['id']
                    or audio.get('src') != 'audio/master.mp3'
                    or audio.get('clipBegin') != _clock(expected['start'])
                    or audio.get('clipEnd') != _clock(expected['end'])
                    or expected['end'] <= expected['start'] or abs(expected['start'] - cursor) > 1e-6
                    or expected['id'] not in text_nodes
                    or sha256(text_nodes[expected['id']].encode()).hexdigest() != expected['text_sha256']):
                raise ValueError('An EPUB overlay does not match its exact text and bounded audio interval.')
            cursor = expected['end']
        durations = package.findall('{' + OPF + '}metadata/{' + OPF + '}meta[@property="media:duration"]')
        if (len(durations) != 2 or any(node.text != _clock(provenance['duration']) for node in durations)
                or {node.get('refines') for node in durations} != {None, '#overlay'}
                or abs(cursor - provenance['duration']) > 1e-6):
            raise ValueError('EPUB overlay duration does not cover the measured presentation.')
        nav = document('EPUB/nav.xhtml')
        _safe_xhtml(nav, names={'styles.css', 'source.xhtml', 'content.xhtml'})
        for link in nav.findall('.//{' + XHTML + '}a'):
            href = link.get('href', '')
            if href != 'source.xhtml' and not (href.startswith('content.xhtml#') and href.split('#')[1] in text_nodes):
                raise ValueError('EPUB navigation points outside the packaged text.')
        if provenance['schema'] == 'resonance-epub/2':
            _epub_v2_source(source, provenance, check)
            _epub_v2_structure(content, overlay, nav, intervals, provenance, check)
            _epub_v2_package(container, package, content, nav, source, provenance, check)
        digest, size = sha256(), 0
        with archive.open('EPUB/audio/master.mp3') as stream:
            while block := stream.read(1024 * 1024):
                check(); size += len(block); digest.update(block)
                if size > max_bytes:
                    raise ValueError('EPUB audio exceeds its verification budget.')
        if {'sha256': digest.hexdigest(), 'size': size} != provenance.get('audio', {}).get('identity'):
            raise ValueError('Packaged audio differs from the verified derivative identity.')
        check()
        return provenance



def inspect_epub(path, *, cancelled=lambda: False, max_bytes=32 * 1024**3):
    """Read-only verification of this bounded profile; independent EPUBCheck is separate."""
    _integer(max_bytes, 'EPUB byte budget', 1, 2 * 1024**4)
    try:
        return _inspect_epub(path, cancelled=cancelled, max_bytes=max_bytes)
    except (KeyError, TypeError, AttributeError, IndexError, RecursionError, OverflowError) as exc:
        raise ValueError('The EPUB publication metadata is invalid or incomplete.') from exc


def _read(path, expected, check, *, copy_to=None, collect=False):
    if (type(expected) is not dict or set(expected) - {'name', 'size', 'sha256'}
            or type(expected.get('size')) is not int or expected['size'] < 0
            or not isinstance(expected.get('sha256'), str) or not _HASH.fullmatch(expected['sha256'])):
        raise ValueError('A source artifact has an invalid content receipt.')
    if collect and expected['size'] > MAX_JSON_BYTES:
        raise ValueError('Publication metadata exceeds its JSON budget.')
    total, hashed, chunks = 0, sha256(), []
    with ExitStack() as stack:
        source = stack.enter_context(verified_reader(path))
        if os.fstat(source.fileno()).st_size != expected['size']:
            raise ValueError('A source artifact changed size.')
        target = stack.enter_context(Path(copy_to).open('xb')) if copy_to is not None else None
        while block := source.read(1024 * 1024):
            check()
            total += len(block)
            if total > expected['size']:
                raise ValueError('A source artifact grew beyond its verified size.')
            hashed.update(block)
            if target is not None:
                target.write(block)
            if collect:
                chunks.append(block)
        if target is not None:
            target.flush()
            os.fsync(target.fileno())
    check()
    if total != expected['size'] or hashed.hexdigest() != expected['sha256']:
        raise ValueError('A source artifact differs from its recorded checksum.')
    return b''.join(chunks) if collect else {'size': total, 'sha256': hashed.hexdigest()}


def _digest(path, check, maximum):
    info = regular_file(path)
    if info.st_size > maximum:
        raise ValueError('Publication exceeds its selected byte budget.')
    hashed, total = sha256(), 0
    with verified_reader(path, expected_identity=file_identity(info)) as stream:
        while block := stream.read(1024 * 1024):
            check()
            total += len(block)
            if total > maximum:
                raise ValueError('Publication grew beyond its selected byte budget.')
            hashed.update(block)
    check()
    if total != info.st_size:
        raise ValueError('Publication changed while being verified.')
    return {'size': total, 'sha256': hashed.hexdigest()}


def _json_snapshot(path, check):
    info = regular_file(path)
    if info.st_nlink != 1 or info.st_size > MAX_JSON_BYTES:
        raise ValueError('Publication metadata requires bounded independent files.')
    with verified_reader(path, expected_identity=file_identity(info)) as stream:
        raw = stream.read(MAX_JSON_BYTES + 1)
    check()
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError('Publication metadata exceeds its JSON budget.')
    value = _json(raw)
    if type(value) is not dict:
        raise ValueError('Publication metadata requires a JSON object.')
    return value, {'size': len(raw), 'sha256': sha256(raw).hexdigest()}


def _publication_receipt(value, identity):
    if (not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{32}', identity)
            or type(value) is not dict
            or set(value) != {'schema', 'id', 'status', 'format', 'project_root', 'output',
                             'artifact', 'source', 'created', 'notice'}
            or value['schema'] != 'resonance-publication/2' or value['id'] != identity
            or value['status'] not in ('prepared', 'complete')
            or value['format'] not in ('epub', 'daisy-2.02', 'pcm-parts')
            or not isinstance(value['project_root'], str) or not Path(value['project_root']).is_absolute()
            or not isinstance(value['output'], str) or not Path(value['output']).is_absolute()):
        raise ValueError('Invalid saved publication receipt.')
    artifact = value['artifact']
    if (type(artifact) is not dict or set(artifact) != {'size', 'sha256'}
            or type(artifact['size']) is not int or artifact['size'] <= 0
            or not isinstance(artifact['sha256'], str) or not _HASH.fullmatch(artifact['sha256'])
            or type(value['source']) is not dict
            or not isinstance(value['source'].get('job_id'), str)
            or not _HASH.fullmatch(value['source']['job_id'])
            or not isinstance(value['source'].get('project_sha256'), str)
            or not _HASH.fullmatch(value['source']['project_sha256'])):
        raise ValueError('Invalid publication content or source receipt.')
    _text(value['notice'], 'Publication notice', maximum=8192)
    if not isinstance(value['created'], str) or not re.fullmatch(
            r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z', value['created']):
        raise ValueError('Invalid publication creation time.')
    return value


class PublicationService:
    """One adapter over this application's existing typed completed renders.

    Resource requests are optional for headless embedding. Desktop callers
    supply the existing per-library broker; no other renderer is constructed.
    """
    def __init__(self, project_dir, *, private_root, ffmpeg=None,
                 max_bytes=32 * 1024**3, timeout=3600, reserve_bytes=64 * 1024**2,
                 broker=None, operation_id=None, expected_plan_sha256=None):
        self.root = checked_directory(project_dir)
        self.private_root = checked_directory(private_root)
        self.ffmpeg = ffmpeg
        self.max_bytes = _integer(max_bytes, 'Publication byte budget', 1024, 2 * 1024**4)
        self.timeout = finite(timeout, 'Publication time budget', 1, 86400)
        self.reserve_bytes = _integer(reserve_bytes, 'Publication free-space reserve', 0, 2 * 1024**4)
        self.broker, self.operation_id = broker, operation_id
        if expected_plan_sha256 is not None and (not isinstance(expected_plan_sha256, str)
                or not _HASH.fullmatch(expected_plan_sha256)):
            raise ValueError('Expected publication plan identity is invalid.')
        self.expected_plan_sha256 = expected_plan_sha256

    def publications(self, *, cancelled=lambda: False):
        """Bounded saved metadata; current output bytes need explicit verify."""
        def check():
            if cancelled():
                raise PublicationCancelled('Publication discovery cancelled.')
        check()
        rows, count = [], 0
        with os.scandir(self.root) as entries:
            for item in entries:
                check()
                count += 1
                if count > 100000:
                    raise ValueError('The audio project exceeds its publication discovery budget.')
                match = re.fullmatch(r'publication-([0-9a-f]{32})\.json', item.name)
                if match is not None:
                    value = read_json(self.root / item.name, limit=MAX_JSON_BYTES)
                    check()
                    rows.append(_publication_receipt(value, match[1]))
                    check()
                    if len(rows) > 1000:
                        raise ValueError('The project exceeds its publication receipt budget.')
        check()
        result = tuple(sorted(rows, key=lambda row: (row['created'], row['id'])))
        check()
        return result

    def _source(self, run_key, check, progress):
        if not isinstance(run_key, str) or not _HASH.fullmatch(run_key):
            raise ValueError('Choose an exact completed production identity.')
        directory = checked_directory(checked_directory(self.root / 'renders') / run_key)
        result, result_proof = _json_snapshot(directory / 'complete.json', check)
        raw_plan, plan_file_proof = _json_snapshot(self.root / ('plan-' + run_key + '.json'), check)
        plan = ProductionPlan.from_dict(raw_plan)
        if self.expected_plan_sha256 is not None and digest(plan.to_dict()) != self.expected_plan_sha256:
            raise ValueError('The current Studio plan differs from this completed audio. Render the reviewed plan first.')
        if (type(result.get('schema_version')) is not int or result['schema_version'] != 1
                or result.get('status') != 'complete'
                or result.get('run_key') != run_key or result.get('source_sha256') != plan.source_sha256
                or result.get('plan_sha256') != digest(plan.to_dict())
                or type(result.get('sample_rate')) is not int or result['sample_rate'] != plan.sample_rate
                or type(result.get('frames')) is not int or result['frames'] < 1):
            raise ValueError('The completed audio lacks its exact typed-plan binding. '
                             'Render / resume this plan to verify and bind a legacy receipt first.')
        artifacts = result.get('files')
        if type(artifacts) is not list or not 3 <= len(artifacts) <= 100000:
            raise ValueError('The completed production has no bounded artifact manifest.')
        total, names, paths, documents = 0, set(), {}, {}
        for index, artifact in enumerate(artifacts, 1):
            check()
            if (type(artifact) is not dict or set(artifact) != {'name', 'size', 'sha256'}
                    or not isinstance(artifact['name'], str)):
                raise ValueError('Invalid completed artifact receipt.')
            name = filename_component(artifact['name'])
            if name.casefold() in names or '/' in name or '\\' in name:
                raise ValueError('Duplicate or non-local completed artifact name.')
            names.add(name.casefold())
            _integer(artifact['size'], 'Completed artifact size', 0, self.max_bytes)
            total += artifact['size']
            if total > self.max_bytes:
                raise ValueError('The completed artifact graph exceeds the publication byte budget.')
            path = directory / name
            progress(f'Verifying completed audio artifact {index}/{len(artifacts)}')
            raw = _read(path, artifact, check, collect=name == 'timeline.json')
            paths[name] = path, artifact
            if name == 'timeline.json':
                documents[name] = _json(raw)
        if not {'master.wav', 'timeline.json', 'subtitles.srt'} <= paths.keys():
            raise ValueError('The completed production lacks its WAV master or measured timeline.')
        timeline = documents['timeline.json']
        _, _, duration = _segments(plan, timeline, check)
        info = audio.wav_info(paths['master.wav'][0])
        if (info.frames != result['frames'] or info.rate != plan.sample_rate or info.channels != 2
                or canonical(timeline['chapters']) != canonical(result.get('chapters'))
                or result.get('input_kind', 'script') != plan.input_kind
                or duration != info.seconds
                or finite(result.get('duration_seconds'), 'Completed duration', 0, 365 * 86400) != info.seconds):
            raise ValueError('The actual WAV master differs from its measured plan and timeline.')
        proof = {'job_id': run_key, 'job_sha256': result_proof['sha256'],
            'project_sha256': digest(plan.to_dict()), 'plan_file_sha256': plan_file_proof['sha256'],
            'source_script_sha256': plan.source_sha256,
            'artifacts': [{'name': name, 'size': receipt['size'], 'sha256': receipt['sha256']}
                          for name, (_, receipt) in sorted(paths.items())]}
        return plan, timeline, paths, proof, info

    def review_pcm_parts(self, run_key, output, *, book_plan, part_index, maximum_ms,
                         name_template='{index:04d} - {book} - {part}',
                         source_guard, cancelled=lambda: False, progress=None, approval=None):
        """Review completed frame ranges without discovering any live runtime."""
        from .measured_audio import review
        return review(self, run_key, output, book=book_plan, part_index=part_index,
            maximum_ms=maximum_ms, name_template=name_template, source_guard=source_guard,
            cancelled=cancelled, progress=progress, approval=approval)

    def _reviewed_dialogue_range(self, run_key, line_id, check):
        if self.expected_plan_sha256 is None:
            raise ValueError('Verify the current Studio project before using a rendered dialogue line.')
        if not isinstance(line_id, str) or not line_id:
            raise ValueError('Select a dialogue line.')
        from ..progress import report_progress
        _, timeline, paths, _, info = self._source(
            run_key, check, lambda phase: report_progress(phase=phase))
        matches = []
        for row in timeline['lines']:
            check()
            if row.get('event_id') == line_id:
                matches.append(row)
        check()
        if len(matches) != 1:
            raise ValueError('The completed timeline does not identify this exact spoken line.')
        row = matches[0]
        path, receipt = paths['master.wav']
        return path, receipt, info, row['start_frame'], row['end_frame']

    def review_line_playback(self, run_key, line_id, *, cancelled=lambda: False):
        """Find one measured dialogue interval in the exact completed audio."""
        def check():
            if cancelled():
                raise InterruptedError('Dialogue playback preparation stopped.')

        check()
        with project_lock(self.root):
            check()
            path, _, info, start, end = self._reviewed_dialogue_range(run_key, line_id, check)
            result = path, start / info.rate, end / info.rate
        check()
        return result

    def export_dialogue_line(self, run_key, line_id, destination, *, approval=None,
                             cancelled=lambda: False):
        """Copy the exact measured mix frames of one line into a standalone WAV."""
        def check():
            if cancelled():
                raise InterruptedError('Dialogue WAV export stopped.')

        check()
        destination = Path(destination).absolute()
        if destination.suffix.casefold() != '.wav' or destination.resolve().is_relative_to(self.root):
            raise ValueError('Choose a WAV destination outside the rendered audio project.')
        new_only = approval is None
        if new_only:
            approval = capture_export_destination(destination, private_root=self.private_root, cancelled=cancelled)

        check()
        with project_lock(self.root), BytesIO() as payload:
            check()
            path, receipt, info, start, end = self._reviewed_dialogue_range(run_key, line_id, check)
            width, frames = info.channels * 2, end - start
            if frames * width > 32 * 1024**2:
                raise ValueError('Choose a dialogue line with at most 32 MiB of PCM.')
            with verified_reader(path) as stream:
                # Revalidate geometry against the held file, including the data
                # offset: equal duration/rate/channels alone do not identify it.
                check()
                stat = os.fstat(stream.fileno())
                if (stat.st_size != receipt['size'] or
                        audio.wav_info(path, expected_identity=file_identity(stat)) != info):
                    raise ValueError('The rendered master geometry changed before dialogue export.')
                # Hash the very bytes from which the excerpt is copied. A second
                # pathname read or a later seek/copy would not bind those bytes.
                begin = info.data_offset + start * width
                finish = begin + frames * width
                hashed, total, copied = sha256(), 0, 0
                with wave.open(payload, 'wb') as writer:
                    writer.setparams((info.channels, 2, info.rate, frames, 'NONE', 'not compressed'))
                    while total < receipt['size']:
                        check()
                        block = stream.read(min(1024 * 1024, receipt['size'] - total))
                        if not block:
                            raise ValueError('The rendered master ended before its recorded size.')
                        hashed.update(block)
                        low, high = max(begin, total), min(finish, total + len(block))
                        if low < high:
                            writer.writeframesraw(block[low - total:high - total])
                            copied += high - low
                        total += len(block)
                    check()
                    if (stream.read(1) or copied != frames * width or
                            hashed.hexdigest() != receipt['sha256']):
                        raise ValueError('The rendered master changed before the line could be exported.')
            write_binary_export(destination, payload.getvalue(), private_root=self.private_root,
                                require_absent=new_only, approval=approval, cancelled=cancelled)
            return {'path': str(destination), 'frames': frames, 'sample_rate': info.rate,
                    'source_sha256': receipt['sha256']}


    def export_pcm_parts(self, run_key, output, *, book_plan, part_index, maximum_ms,
                         review_sha256, name_template='{index:04d} - {book} - {part}',
                         source_guard, cancelled=lambda: False, progress=None, approval=None):
        return self._export(run_key, output, book_format='pcm-parts', language='und',
            creator='', publisher='', cancelled=cancelled, progress=progress, approval=approval,
            measured=(book_plan, part_index, maximum_ms, name_template, review_sha256, source_guard))

    def export_epub(self, run_key, output, *, language='und', creator='', cancelled=lambda: False,
                    progress=None, approval=None):
        return self._export(run_key, output, book_format='epub', language=language, creator=creator,
                            publisher='', cancelled=cancelled, progress=progress, approval=approval)

    def export_daisy(self, run_key, output, *, publisher, language='und', creator='',
                     cancelled=lambda: False, progress=None, approval=None):
        return self._export(run_key, output, book_format='daisy-2.02', language=language,
                            creator=creator, publisher=publisher, cancelled=cancelled,
                            progress=progress, approval=approval)

    def _export(self, run_key, output, *, book_format, language, creator, publisher,
                cancelled, progress, approval, measured=None):
        if cancelled():
            raise PublicationCancelled('Publication cancelled; existing completed books are retained.')
        if book_format == 'epub':
            label, suffix, notice, inspect = 'EPUB', '.epub', NOTICE, inspect_epub
            schema, audio_member = 'resonance-epub/2', 'EPUB/audio/master.mp3'
        elif book_format == 'pcm-parts':
            from . import measured_audio
            from .book_plan import BookPlan
            if type(measured) is not tuple or len(measured) != 6:
                raise ValueError('Measured publication requires its explicit reviewed Book settings.')
            book, part_index, maximum_ms, name_template, review_sha256, source_guard = measured
            if (not isinstance(book, BookPlan) or not callable(source_guard)
                    or type(review_sha256) is not str or not _HASH.fullmatch(review_sha256)):
                raise ValueError('Review the exact completed Book frames before publication.')
            book.job_id(part_index)
            measured_audio.options(maximum_ms, name_template)
            label, suffix, notice, inspect = 'Measured PCM', '.zip', measured_audio.NOTICE, measured_audio.inspect
            schema, audio_member = measured_audio.SCHEMA, None
        else:
            from . import daisy
            daisy.language_tag(language)
            publisher = _text(publisher, 'DAISY publisher', maximum=512)
            label, suffix, notice, inspect = 'DAISY', '.zip', daisy.NOTICE, daisy.inspect_daisy
            schema, audio_member = 'resonance-daisy-2.02/2', 'master.mp3'
        language = language_tag(language)
        creator = _text(creator, 'Creator', maximum=512, empty=True)
        captured = capture_export_destination(output, private_root=self.private_root, cancelled=cancelled)
        if cancelled():
            raise PublicationCancelled('Publication cancelled; existing completed books are retained.')
        if approval is not None and (type(approval) is not ExportDestination or approval != captured):
            raise ValueError('The selected export destination changed. Choose it again.')
        approval = captured if approval is None else approval
        output, parent = approval.target, checked_directory(approval.target.parent)
        if not approval.require_absent:
            raise FileExistsError('Choose a new publication filename; completed books are not overwritten.')
        if output.suffix.casefold() != suffix:
            raise ValueError('Choose a new ' + suffix + ' publication filename.')
        if output.is_relative_to(self.root):
            raise ValueError('Choose a publication outside its source audio project.')
        started, identity = monotonic(), uuid4().hex
        live_stage, lease, last_budget_check = None, None, 0.0
        receipt_path = self.root / ('publication-' + identity + '.json')
        observer = progress

        def progress(message):
            if observer is not None:
                try:
                    observer(message)
                except Exception:
                    pass

        def check():
            nonlocal last_budget_check
            if cancelled() or (lease is not None and lease.cancelled()):
                raise PublicationCancelled('Publication cancelled; existing completed books are retained.')
            now = monotonic()
            if now - started > self.timeout:
                raise TimeoutError('Publication exceeded its selected time budget.')
            if live_stage is not None and now - last_budget_check >= .25:
                last_budget_check = now
                total = 0
                with os.scandir(live_stage) as entries:
                    for count, item in enumerate(entries, 1):
                        if count > 16:
                            raise ValueError('Publication staging has unexpected files.')
                        total += regular_file(Path(live_stage) / item.name).st_size
                if total > self.max_bytes:
                    raise ValueError('Publication exceeded its working-disk byte budget.')
                if shutil.disk_usage(parent).free < self.reserve_bytes:
                    raise OSError('Publication reached its selected free-space reserve.')

        def external_stop():
            return cancelled() or monotonic() - started > self.timeout

        def stopping():
            check()
            return False

        def scope():
            check()
            current = capture_export_destination(approval.requested, private_root=self.private_root)
            if current.state is not None:
                raise FileExistsError('The selected publication filename became occupied.')
            if current != approval:
                raise ValueError('The selected publication directory changed.')
            if book_format == 'pcm-parts':
                source_guard()
                check()

        check()
        with _PublicationCompletion() as completion, project_lock(self.root), ExitStack() as resources:
            check()
            plan, timeline, paths, source_proof, info = self._source(run_key, check, progress)
            production_proof = source_proof
            if book_format == 'pcm-parts':
                source_proof, measured_documents = measured_audio.context(self, plan, timeline, paths,
                    production_proof, book, part_index, source_guard, check)
                pcm_info = measured_audio.pcm_info(paths['master.wav'][0], timeline, plan, check)
                measured_content = measured_audio.content_review(plan, timeline, source_proof, pcm_info,
                    maximum_ms, name_template, check)
                if measured_audio.review_document(measured_content, approval)['approval_sha256'] != review_sha256:
                    raise ValueError('Measured frames, names, source or destination changed. Review them again.')
            # An independent WAV copy and decoded verification copy never
            # coexist. Budget also covers MP3+ZIP, XML and a fixed reserve.
            rate = info.rate if info.rate in (16000, 22050, 24000, 32000, 44100, 48000) else 48000
            estimated_mp3 = math.ceil(info.seconds * 24000) + 1024**2
            decoded_bytes = math.ceil(info.frames * rate / info.rate) * 4 + 16384
            working = max(info.data_size + 16384, decoded_bytes) + estimated_mp3 * 2 + MAX_XML_TOTAL + 1024**2
            if book_format == 'pcm-parts':
                working = (info.data_size + sum(map(len, measured_documents.values()))
                    + len(encode(measured_content)) * 2 + 512 * 1024)
            if working > self.max_bytes:
                raise ValueError('Verified publication staging exceeds the selected byte budget.')
            if shutil.disk_usage(parent).free < working + self.reserve_bytes:
                raise OSError('Not enough free disk for verified publication staging and its reserve.')
            if self.broker is not None:
                from ..operations import ResourceBroker, ResourceRequest
                if not isinstance(self.broker, ResourceBroker) or self.broker.limits.memory_bytes == 0:
                    raise ValueError('Configure positive shared local resources for publication.')
                request = ResourceRequest(
                    cpu_slots=1 if book_format == 'pcm-parts' else self.broker.limits.cpu_slots,
                    memory_bytes=256 * 1024**2 if book_format == 'pcm-parts' else self.broker.limits.memory_bytes,
                    disk_bytes=working, disk_path=parent)
                progress('Waiting for shared local publication resources.')
                lease = resources.enter_context(self.broker.reserve(request,
                    operation_id=self.operation_id or 'publication:' + identity,
                    cancelled=external_stop, timeout=min(60, self.timeout), run_timeout=self.timeout))
            scope()
            with TemporaryDirectory(prefix='.publication-', dir=parent) as temporary:
                stage = live_stage = checked_directory(temporary)
                if book_format == 'pcm-parts':
                    staged = stage / 'publication.zip'
                    provenance = {'schema': schema, 'publication_id': identity,
                        'created': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                        'source': source_proof}
                    progress('Packaging exact measured PCM frames without synthesis or decoding')
                    measured_audio.package(staged, paths['master.wav'][0], measured_content, provenance,
                        measured_documents, check=check, max_bytes=self.max_bytes)
                else:
                    pcm, encoded, decoded = stage / 'source.wav', stage / 'master.mp3', stage / 'decoded.wav'
                    master, master_proof = paths['master.wav']
                    _read(master, master_proof, check, copy_to=pcm)
                    from .runtime import resolve_ffmpeg
                    ffmpeg = resolve_ffmpeg(self.ffmpeg)
                    if ffmpeg is None:
                        raise ValueError('Select an installed reviewed FFmpeg executable for publication.')
                    processor = audio.ffmpeg_identity(ffmpeg, cancelled=stopping)
                    progress('Encoding verified local audio as MP3')
                    # One final output-rate sample covers fractional resampling
                    # endpoints; it is padding, never an invented spoken interval.
                    audio.run_ffmpeg(ffmpeg, ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(pcm),
                        '-map', '0:a:0', '-af', f'aresample={rate},apad=pad_len=1', '-ac', '2',
                        '-c:a', 'libmp3lame', '-b:a', '192k', '-f', 'mp3', '-n', str(encoded)], cancelled=stopping)
                    audio.correct_ffmpeg_mp3_delay(encoded, expected_rate=rate,
                        expected_channels=2,
                        expected_frames=info.frames + 1 if rate == info.rate else None,
                        check=check)
                    check()
                    pcm.unlink()
                    progress('Decoding the packaged MP3 to verify actual duration and format')
                    audio.run_ffmpeg(ffmpeg, ['-protocol_whitelist', 'file', '-f', 'mp3', '-i', str(encoded),
                        '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 'wav', '-rf64', 'always',
                        '-n', str(decoded)], cancelled=stopping)
                    observed = audio.wav_info(decoded)
                    if (observed.rate != rate or observed.channels != 2
                            or observed.frames < math.ceil(info.frames * rate / info.rate)
                            or observed.frames > math.ceil(info.frames * rate / info.rate) + 2304):
                        raise ValueError('The encoded MP3 does not cover the exact measured master within codec padding.')
                    decoded.unlink()
                    audio_identity = _digest(encoded, check, self.max_bytes)
                    provenance = {'schema': schema, 'publication_id': identity,
                        'created': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                        'source': source_proof,
                        'audio': {'identity': audio_identity, 'media_type': 'audio/mpeg', 'codec': 'mp3',
                            'duration': observed.seconds, 'sample_rate': observed.rate, 'channels': observed.channels,
                            'decoded_frames': observed.frames, 'source_artifact': 'master.wav', 'reused': False,
                            'processor': processor, 'resampling_tail_samples': 1},
                        'validation': {'zip_xml_graph': 'verified on export', 'decoded_mp3': 'verified on export',
                            'epubcheck' if book_format == 'epub' else 'independent_daisy_validator': 'NOT_RUN',
                            'reader_interoperability': 'NOT_RUN'}}
                    parts = (_parts(plan, timeline, provenance, language, creator, check) if book_format == 'epub'
                             else daisy.parts(plan, timeline, provenance, language, creator, publisher, check))
                    raw_size = sum(len(raw) for raw in parts.values()) + audio_identity['size'] + 20
                    if raw_size + audio_identity['size'] > self.max_bytes or sum(len(raw) for raw in parts.values()) > MAX_XML_TOTAL:
                        raise ValueError('Publication text and audio exceed their bounded staging budget.')
                    staged = stage / ('publication' + suffix)
                    progress('Packaging text, navigation and measured media overlays')
                    with ZipFile(staged, 'x', compression=ZIP_DEFLATED, allowZip64=True) as archive:
                        if book_format == 'epub':
                            mimetype = ZipInfo('mimetype')
                            mimetype.compress_type = ZIP_STORED
                            archive.writestr(mimetype, b'application/epub+zip')
                        for name, raw in parts.items():
                            check()
                            archive.writestr(name, raw)
                        member = ZipInfo(audio_member)
                        member.compress_type = ZIP_STORED
                        hashed, count = sha256(), 0
                        with verified_reader(encoded) as source, archive.open(member, 'w', force_zip64=True) as target:
                            while block := source.read(1024 * 1024):
                                check()
                                count += len(block)
                                if count > audio_identity['size']:
                                    raise ValueError('Staged MP3 grew during publication.')
                                hashed.update(block)
                                target.write(block)
                        if {'size': count, 'sha256': hashed.hexdigest()} != audio_identity:
                            raise ValueError('The staged MP3 changed during packaging.')
                inspect(staged, cancelled=stopping, max_bytes=self.max_bytes)
                artifact = _digest(staged, check, self.max_bytes)
                progress('Rechecking exact source receipts before publication')
                if self._source(run_key, check, lambda _: None)[3] != production_proof:
                    raise ValueError('The completed source changed during publication.')
                scope()
                record = {'schema': 'resonance-publication/2', 'id': identity, 'status': 'prepared',
                    'format': book_format, 'project_root': str(self.root), 'output': str(output),
                    'artifact': artifact, 'source': source_proof, 'created': provenance['created'], 'notice': notice}
                if os.path.lexists(receipt_path):
                    raise FileExistsError('The new publication receipt identity is already occupied.')
                atomic_json(receipt_path, record)
                progress('Publication prepared; recovery receipt ' + identity)
                scope()
                stage_identity = file_identity(regular_file(staged))
                stage_directory_identity = (stage.stat().st_dev, stage.stat().st_ino)

                def before_publish():
                    if book_format != 'pcm-parts':
                        return stopping()
                    scope()
                    checked_directory(stage)
                    if (stage.stat().st_dev, stage.stat().st_ino) != stage_directory_identity:
                        raise ValueError('The measured publication stage changed.')
                    if file_identity(regular_file(staged)) != stage_identity:
                        raise ValueError('The measured publication bytes changed before commit.')
                    if self._source(run_key, check, lambda _: None)[3] != production_proof:
                        raise ValueError('The completed source changed before measured publication.')
                    source_guard()
                    scope()
                    return False

                try:
                    publish_noreplace(staged, output, cancelled=before_publish)
                    # The move is the publication boundary. Late cancellation
                    # cannot erase a completed book or turn it into a retry.
                    final_deadline = monotonic() + min(60, self.timeout)

                    def final_check():
                        if monotonic() > final_deadline:
                            raise TimeoutError('The published book needs explicit receipt verification.')

                    if _digest(output, final_check, self.max_bytes) != artifact:
                        raise ValueError('The published book changed before final receipt verification.')
                    record['status'] = 'complete'
                    atomic_json(receipt_path, record)
                    completion.receipt = dict(record)
                except PublicationCancelled:
                    # The final publication callback runs only before the move.
                    # A prepared receipt is retained, but no new book exists.
                    raise
                except Exception as exc:
                    raise RuntimeError('Publication needs explicit verification using saved receipt '
                                       + identity + '. Do not repeat the export over an existing book.') from exc
                progress(label + ' saved and its exact bytes verified')
        return completion.receipt

    def verify(self, publication_id, *, output=None, cancelled=lambda: False):
        """Verify bytes offline; restored external paths require explicit selection."""
        if not isinstance(publication_id, str) or not re.fullmatch('[0-9a-f]{32}', publication_id):
            raise ValueError('Choose a saved publication receipt identity.')
        started = monotonic()

        def check():
            if cancelled():
                raise PublicationCancelled('Publication verification cancelled.')
            if monotonic() - started > self.timeout:
                raise TimeoutError('Publication verification exceeded its time budget.')

        check()
        with project_lock(self.root):
            check()
            path = self.root / ('publication-' + publication_id + '.json')
            record = _publication_receipt(read_json(path, limit=MAX_JSON_BYTES), publication_id)
            check()
            if record['project_root'] != str(self.root) and output is None:
                raise ValueError('This receipt was restored elsewhere. Explicitly select the existing book to verify.')
            selected = local_path(output if output is not None else record['output'])
            if _digest(selected, check, self.max_bytes) != record['artifact']:
                raise ValueError('The selected publication differs from its saved content receipt.')
            inspect = inspect_epub
            if record['format'] == 'daisy-2.02':
                from .daisy import inspect_daisy
                inspect = inspect_daisy
            elif record['format'] == 'pcm-parts':
                from .measured_audio import inspect as inspect_pcm_parts
                inspect = inspect_pcm_parts
            provenance = inspect(selected,
                cancelled=lambda: cancelled() or monotonic() - started > self.timeout, max_bytes=self.max_bytes)
            check()
            if (provenance.get('publication_id') != publication_id
                    or canonical(provenance.get('source')) != canonical(record['source'])):
                raise ValueError('Publication provenance differs from the saved source receipt.')
            # Recover a move whose directory fsync failed before its receipt
            # could be completed. Verification never rewrites the book itself.
            check()
            _sync_directory(selected.parent)
            check()
            # The sync can outlive a concurrently changed external archive.
            # Rehash after it, immediately before accepting the receipt.
            if _digest(selected, check, self.max_bytes) != record['artifact']:
                raise ValueError('The publication changed during structural verification or directory sync.')
            check()
            record.update(status='complete', project_root=str(self.root), output=str(selected))
            atomic_json(path, record)
            return record
