"""Bounded document structure and exact retained-source selection for translation.

This is a derivative-text adapter to the existing ReadingDesk and translation
service. It does not interpret Word/PDF layout or create quotation authority.
"""
from dataclasses import asdict
from hashlib import sha256
import html
import re
from time import monotonic

from .models import canonical, text
from ..reader.reading_state import _location
from ..reader.legacy_reading import MAX_SOURCE_ORDINAL

SCHEMA = 'carr-translation-structure/1'
MAX_DOCUMENTS = 32
MAX_SECTIONS = 10000
MAX_CHARACTERS = 2_000_000


def _origin(value, fragment):
    if value is None:
        return
    if (type(value) is not dict or set(value) != {'location', 'ordinal', 'start', 'end'}
            or type(value['ordinal']) is not int or not 1 <= value['ordinal'] <= MAX_SOURCE_ORDINAL
            or type(value['start']) is not int or type(value['end']) is not int
            or not 0 <= value['start'] <= value['end'] <= MAX_CHARACTERS
            or value['end'] - value['start'] != len(fragment)):
        raise ValueError('Invalid exact translation source range.')
    _location(value['location'])


def source_text(document):
    return '\n\n'.join(''.join(section['text'] for section in item['sections'])
                       for item in document['documents'])


def _structure_stop(cancelled):
    if cancelled():
        raise InterruptedError('Translation document validation cancelled.')


def validate_structure(document, value=None, *, cancelled=lambda: False):
    _structure_stop(cancelled)
    if (type(document) is not dict or set(document) != {'schema', 'documents'}
            or document['schema'] != SCHEMA or type(document['documents']) is not list
            or not 1 <= len(document['documents']) <= MAX_DOCUMENTS):
        raise ValueError('Choose a bounded ordered translation document selection.')
    count = characters = 0
    for item in document['documents']:
        _structure_stop(cancelled)
        if (type(item) is not dict or set(item) != {'title', 'kind', 'sections', 'context'}
                or item['kind'] not in ('selected-text', 'document', 'range', 'chapter')
                or type(item['sections']) is not list or not item['sections']):
            raise ValueError('Invalid translation document structure.')
        text(item['title'], 'translation document title',
             maximum=16384 if item['context'] is not None else 512)
        count += len(item['sections'])
        if count > MAX_SECTIONS:
            raise ValueError('The translation selection exceeds its section allowance.')
        for section in item['sections']:
            _structure_stop(cancelled)
            if (type(section) is not dict or set(section) != {'kind', 'level', 'text', 'origin'}
                    or section['kind'] not in ('heading', 'paragraph', 'literal')
                    or type(section['level']) is not int
                    or (not 1 <= section['level'] <= 6 if section['kind'] == 'heading' else section['level'] != 0)):
                raise ValueError('Invalid translation heading or paragraph boundary.')
            fragment = text(section['text'], 'translation structure text', maximum=MAX_CHARACTERS, empty=True)
            if not fragment:
                raise ValueError('Empty translation sections are not stored.')
            characters += len(fragment)
            if characters > MAX_CHARACTERS:
                raise ValueError('The complete translation selection exceeds two million characters.')
            _origin(section['origin'], fragment)
        _structure_stop(cancelled)
        _validate_context(item, cancelled=cancelled)
    _structure_stop(cancelled)
    result = source_text(document)
    text(result, 'selected translation document', maximum=MAX_CHARACTERS)
    if value is not None and result != value:
        raise ValueError('Translation structure does not match the immutable selected text.')
    _structure_stop(cancelled)
    return document


def _validate_context(item, *, cancelled=lambda: False):
    _structure_stop(cancelled)
    context = item['context']
    if context is None:
        if (item['kind'] != 'selected-text'
                or any(section['origin'] is not None for section in item['sections'])):
            raise ValueError('Source fragments require their exact retained document context.')
        _structure_stop(cancelled)
        return
    if item['kind'] == 'selected-text':
        raise ValueError('A retained document cannot claim the independent selected-text profile.')
    if type(context) is not dict or set(context) != {'source_anchor', 'source_metadata', 'source_topic'}:
        raise ValueError('Invalid retained document context.')
    from ..reader.book_source import source_pages, source_context
    value = ''.join(section['text'] for section in item['sections'])
    _structure_stop(cancelled)
    checked = source_context(value, context['source_anchor'], context['source_metadata'], context['source_topic'])
    _structure_stop(cancelled)
    if item['title'] != (checked['source_metadata']['title'] or 'Unknown title'):
        raise ValueError('The retained translation document title differs from its exact source metadata.')
    pages = source_pages(dict(text=value, title=item['title'], warnings=[], **checked))
    _structure_stop(cancelled)
    by_ordinal = {row['ordinal']: row for row in pages}
    separators = {row['source_start'] - 2 for row in pages[1:]}
    offset = 0
    for section in item['sections']:
        _structure_stop(cancelled)
        origin = section['origin']
        if origin is None:
            if not (section['kind'] == 'literal' and section['text'] == '\n\n' and offset in separators):
                raise ValueError('A retained document contains an unbound source fragment.')
        else:
            row = by_ordinal.get(origin['ordinal'])
            if (row is None or origin['location'] != row['location']
                    or row['source_start'] + origin['start'] != offset
                    or origin['end'] > len(row['raw_text'])
                    or row['raw_text'][origin['start']:origin['end']] != section['text']):
                raise ValueError('The translation fragment does not match its retained page context.')
        offset += len(section['text'])
    _structure_stop(cancelled)


def structure_hash(document):
    validate_structure(document)
    return sha256(canonical(document).encode('utf-8')).hexdigest()


def blocks(value, *, location=None, ordinal=None, markdown=False, cancelled=lambda: False):
    """Preserve paragraphs, ATX heading levels/markers and fenced code literally."""
    rows, _ = _blocks(value, location=location, ordinal=ordinal, markdown=markdown,
                      cancelled=cancelled)
    return rows


def _blocks(value, *, location=None, ordinal=None, markdown=False, cancelled=lambda: False,
            initial_fence=None, paragraph_ranges=None, fence_ranges=None, identifier_sentence_period=True,
            identifier_sentence_marks=True, identifier_wrapped_marks=True,
            identifier_wrapped_suffix=True):
    """Return page-local source spans and the outgoing Markdown fence state."""
    text(value, 'selected translation text', maximum=MAX_CHARACTERS, empty=True)
    if not value:
        raise ValueError('Choose a nonempty source text section.')
    if type(markdown) is not bool:
        raise TypeError('Choose the explicit plain-text or Markdown structure profile.')
    if location is not None:
        _location(asdict(location))
        if type(ordinal) is not int or not 1 <= ordinal <= MAX_SOURCE_ORDINAL:
            raise ValueError('A retained source ordinal is required.')
    rows, offset, paragraph_start, paragraph = [], 0, 0, []
    fence = initial_fence
    local_fence_start = None

    def emit(kind, fragment, start, level=0):
        if not fragment:
            return
        if kind in ('paragraph', 'heading'):
            from .translation_literals import inline_parts
            pieces = inline_parts(fragment, cancelled=cancelled, markdown=markdown,
                                  identifier_sentence_period=identifier_sentence_period,
                                  identifier_sentence_marks=identifier_sentence_marks,
                                  identifier_wrapped_marks=identifier_wrapped_marks,
                                  identifier_wrapped_suffix=identifier_wrapped_suffix)
            if any(literal for literal, _ in pieces):
                for literal, part in pieces:
                    emit_raw('literal' if literal else kind, part, start, 0 if literal else level)
                    start += len(part)
                return
        emit_raw(kind, fragment, start, level)

    def emit_raw(kind, fragment, start, level=0):
        origin = None if location is None else {'location': asdict(location),
            'ordinal': ordinal, 'start': start, 'end': start + len(fragment)}
        rows.append({'kind': kind, 'level': level, 'text': fragment, 'origin': origin})
        if len(rows) > MAX_SECTIONS:
            raise ValueError('The selected text exceeds its structure allowance.')

    def flush():
        if paragraph:
            fragment = ''.join(paragraph)
            # A paragraph's terminal line ending is source layout, not
            # language. LibreTranslate may translate an empty trailing
            # sentence into a spurious full stop. Capture a literal span
            # for new structures; existing persisted structures and their
            # receipt/chunk numbering remain untouched.
            endings = '\r\n' if markdown else '\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029'
            content = fragment.rstrip(endings)
            first = len(rows)
            emit('paragraph', content, paragraph_start)
            if paragraph_ranges is not None and len(rows) > first:
                paragraph_ranges.append((first, len(rows)))
            emit('literal', fragment[len(content):], paragraph_start + len(content))
            paragraph.clear()

    # Markdown physical lines end only at LF, CRLF or CR. Unicode line
    # separators inside code must not create a synthetic fence boundary.
    lines = (match[0] for match in re.finditer(r'[^\r\n]*(?:\r\n|\r|\n|$)', value) if match[0]) if markdown else value.splitlines(keepends=True)
    for line in lines:
        if cancelled():
            raise InterruptedError('Translation document capture cancelled.')
        match = re.match(r'^[ ]{0,3}(`{3,}|~{3,})', line) if markdown else None
        if match and (fence is not None or match[1][0] == '~' or '`' not in line[match.end():]):
            marker = match[1]
            flush()
            emit('literal', line, offset)
            if fence is None:
                fence = marker
                local_fence_start = len(rows) - 1
            elif (marker[0] == fence[0] and len(marker) >= len(fence)
                  and not line[match.end():].rstrip('\r\n').strip(' \t')):
                if (fence_ranges is not None and local_fence_start is not None
                        and len(rows) > local_fence_start + 2):
                    fence_ranges.append((local_fence_start, len(rows)))
                fence = None
                local_fence_start = None
        elif fence is not None:
            emit('literal', line, offset)
        elif not line.strip():
            flush()
            emit('literal', line, offset)
        elif markdown and (match := re.match(r'^([ ]{0,3})(#{1,6})([ \t]+|(?=\r\n|\r|\n|$))([^\r\n]*)(\r\n|\r|\n)?$', line)):
            flush()
            prefix = match[1] + match[2] + match[3]
            emit('literal', prefix, offset)
            heading, closing = _heading_body(match[4], cancelled=cancelled)
            emit('heading', heading, offset + len(prefix), len(match[2]))
            emit('literal', closing, offset + len(prefix) + len(heading))
            emit('literal', match[5] or '', offset + len(line) - len(match[5] or ''))
        else:
            if not paragraph:
                paragraph_start = offset
            paragraph.append(line)
        offset += len(line)
    flush()
    if ''.join(row['text'] for row in rows) != value:
        raise ValueError('The structure profile did not retain the exact original text.')
    return rows, fence


def capture_text(value, *, title='Selected text', markdown=False, cancelled=lambda: False):
    _structure_stop(cancelled)
    document = {'schema': SCHEMA, 'documents': [{'title': title, 'kind': 'selected-text',
        'sections': blocks(value, markdown=markdown, cancelled=cancelled), 'context': None}]}
    return validate_structure(document, value, cancelled=cancelled)


def capture_library(library, selections, *, markdown=False, cancelled=lambda: False, timeout=60):
    """Use the same current source capture as retained audiobook production."""
    from ..reader.book_source import capture_sources, source_pages
    from ..audio.models import number
    number(timeout, .001, 3600, 'Translation source-capture time allowance')
    deadline = monotonic() + timeout

    def stopped():
        if cancelled():
            raise InterruptedError('Translation source capture cancelled.')
        if monotonic() >= deadline:
            raise TimeoutError('Translation source capture reached its selected allowance.')
        return False

    stopped()
    if type(selections) not in (tuple, list) or not 1 <= len(selections) <= MAX_DOCUMENTS:
        raise ValueError('Choose one to 32 explicit ordered sources.')
    for selected in selections:
        if type(selected) is not dict:
            raise ValueError('Choose an explicit retained document, chapter or source range.')
        if selected.get('kind', 'document') == 'document' and (
                selected.get('first') not in (None, 1) or selected.get('last') is not None):
            raise ValueError('Choose a source range for a partial document.')
    sources = capture_sources(library, selections, max_documents=MAX_DOCUMENTS,
        max_total_characters=MAX_CHARACTERS, timeout=timeout, cancelled=stopped)
    stopped()
    documents, count = [], 0
    for selected, source in zip(selections, sources):
        stopped()
        sections = []
        fence = None  # A new selected document starts an independent Markdown stream.
        for index, page in enumerate(source_pages(source)):
            stopped()
            if index:
                sections.append({'kind': 'literal', 'level': 0, 'text': '\n\n', 'origin': None})
            if page['raw_text']:
                rows, fence = _blocks(page['raw_text'], location=_location(page['location']),
                    ordinal=page['ordinal'], markdown=markdown, cancelled=stopped,
                    initial_fence=fence)
                sections.extend(rows)
            if count + len(sections) > MAX_SECTIONS:
                raise ValueError('Choose a smaller explicit batch within the section allowance.')
        count += len(sections)
        documents.append({'title': source['title'], 'kind': selected.get('kind', 'document'),
            'sections': sections, 'context': {key: source[key] for key in
                ('source_anchor', 'source_metadata', 'source_topic')}})
    return validate_structure({'schema': SCHEMA, 'documents': documents}, cancelled=stopped)


def validate_current_sources(library, document, *, cancelled=lambda: False, timeout=60):
    """Reuse shared source, metadata, topic and full-original authorization."""
    from ..reader.book_source import validate_source
    from ..audio.models import number
    number(timeout, .001, 3600, 'Translation source-validation time allowance')
    deadline = monotonic() + timeout
    def stopped():
        if cancelled():
            raise InterruptedError('Translation source validation cancelled.')
        if monotonic() >= deadline:
            raise TimeoutError('Translation source validation reached its selected allowance.')
        return False
    stopped()
    validate_structure(document, cancelled=stopped)
    stopped()
    for item in document['documents']:
        stopped()
        context = item['context']
        if context is None:
            continue
        remaining = deadline - monotonic()
        if remaining < .001:
            raise TimeoutError('Translation source validation reached its selected allowance.')
        validate_source(library, ''.join(section['text'] for section in item['sections']),
            context['source_anchor'], context['source_metadata'], context['source_topic'],
            timeout=min(60, remaining), cancelled=stopped)
    stopped()
    return document


def section_parts(section, *, splitter=None):
    from .translation_state import split_text
    fragment = section['text']
    if splitter is not None and section['kind'] != 'literal':
        return splitter(fragment) if fragment else ()
    return (split_text(fragment) if fragment.strip()
            else tuple(fragment[index:index + 4500] for index in range(0, len(fragment), 4500)))


def parts_mask_and_boundaries(value, document=None, *, splitter=None):
    """Derive exact receipt parts, mask and section offsets in one partition."""
    from .translation_state import split_text
    if document is None:
        parts = (splitter or split_text)(value)
        return parts, tuple(bool(part.strip()) for part in parts), frozenset()
    validate_structure(document, value)
    parts, mask, boundaries = [], [], set()
    for index, item in enumerate(document['documents']):
        if index:
            boundaries.add(len(parts))
            parts.append('\n\n')
            mask.append(False)
        for section in item['sections']:
            boundaries.add(len(parts))
            for part in section_parts(section, splitter=splitter):
                parts.append(part)
                mask.append(section['kind'] != 'literal' and bool(part.strip()))
    if not any(mask):
        raise ValueError('Choose at least one nonempty paragraph or heading to translate.')
    if ''.join(parts) != value:
        raise ValueError('The structured translation lost source text.')
    return tuple(parts), tuple(mask), frozenset(boundaries)


def parts_and_mask(value, document=None, *, splitter=None):
    parts, mask, _ = parts_mask_and_boundaries(value, document, splitter=splitter)
    return parts, mask


def missing_chunk_separator(previous, part, previous_result, result):
    """Return only the exact whitespace missing at an artificial chunk seam."""
    if (previous_result and result and not previous_result[-1].isspace()
            and not result[0].isspace()):
        return previous[len(previous.rstrip()):] + part[:len(part) - len(part.lstrip())]
    return ''


def join_translation_chunks(parts, translated, *, boundaries=(), cancelled=lambda: False):
    """Keep a source separator lost at an artificial translation chunk seam.

    Provider text and stored receipts remain verbatim. Explicit section starts
    are not chunk seams, and an existing translated separator is never changed
    or duplicated. This is derivative layout assembly, not response repair.
    """
    from .translation_state import MAX_OUTPUT_CHARACTERS
    _structure_stop(cancelled)
    if len(parts) != len(translated):
        raise ValueError('The translated chunk inventory does not match its source.')
    boundaries = frozenset(boundaries)
    output, size = [], 0
    for index, (part, result) in enumerate(zip(parts, translated)):
        _structure_stop(cancelled)
        separator = ''
        if index and index not in boundaries:
            separator = missing_chunk_separator(parts[index - 1], part, translated[index - 1], result)
        size += len(separator) + len(result)
        if size > MAX_OUTPUT_CHARACTERS:
            raise ValueError('Translation output exceeds its storage budget.')
        output.extend((separator, result))
    _structure_stop(cancelled)
    return ''.join(output)


def section_results(document, receipts, *, cancelled=lambda: False, splitter=None):
    """Pair complete, source-bound receipts with their derivatives in source order."""
    from .translation_state import MAX_OUTPUT_CHARACTERS, text_hash
    _structure_stop(cancelled)
    validate_structure(document, cancelled=cancelled)
    _structure_stop(cancelled)
    if type(receipts) not in (list, tuple):
        raise ValueError('Invalid structured translation receipt inventory.')
    cursor, result, output_size = 0, [], 0

    def consume(part, remote):
        nonlocal cursor, output_size
        _structure_stop(cancelled)
        if cursor >= len(receipts):
            raise ValueError('Complete all structured translation sections before exporting.')
        row = receipts[cursor]
        if (type(row) is not dict or type(row.get('index')) is not int
                or row['index'] != cursor or row.get('source_sha256') != text_hash(part)):
            raise ValueError('The structured translation receipt does not match its source chunk.')
        # Preserve the same source-bound literal allowance used by the durable
        # checkpoint validator; provider-generated text keeps its original cap.
        raw_text = row.get('text')
        if not remote and type(raw_text) is str and len(raw_text) > len(part):
            raise ValueError('Literal translation chunks and document separators must remain unchanged.')
        maximum = 200000 if remote else len(part)
        translated = text(raw_text, 'accepted translation text', maximum=maximum, empty=not remote)
        if row.get('translation_sha256') != text_hash(translated):
            raise ValueError('The structured translation receipt failed its output hash check.')
        if not remote and (translated != part or any(key not in row or row[key] is not None for key in (
                'detected_source', 'operation_id', 'request_hash', 'response_sha256'))):
            raise ValueError('Literal translation chunks and document separators must remain unchanged.')
        output_size += len(translated)
        if output_size > MAX_OUTPUT_CHARACTERS:
            raise ValueError('Translation output exceeds its storage budget.')
        cursor += 1
        return translated

    for index, item in enumerate(document['documents']):
        _structure_stop(cancelled)
        if index:
            consume('\n\n', False)
        sections = []
        for section in item['sections']:
            _structure_stop(cancelled)
            parts = section_parts(section, splitter=splitter)
            values = [consume(part, section['kind'] != 'literal' and bool(part.strip())) for part in parts]
            translated = join_translation_chunks(parts, values, cancelled=cancelled)
            # Added source separators also count toward the complete document
            # allowance, rather than only each section's local join allowance.
            output_size += len(translated) - sum(map(len, values))
            if output_size > MAX_OUTPUT_CHARACTERS:
                raise ValueError('Translation output exceeds its storage budget.')
            sections.append({**section, 'translated': translated})
        result.append({**item, 'sections': sections})
    _structure_stop(cancelled)
    if cursor != len(receipts):
        raise ValueError('The structured translation receipt inventory changed.')
    return result


def _heading_body(value, *, cancelled):
    """Split the optional closing marker in a bounded, cancellable reverse scan."""
    _structure_stop(cancelled)

    def retreat(index, characters):
        start = index
        while index and value[index - 1] in characters:
            index -= 1
            if (start - index) % 1024 == 0:
                _structure_stop(cancelled)
        return index

    marker_end = retreat(len(value), ' \t')
    marker_start = retreat(marker_end, '#')
    if marker_start == marker_end:
        return value, ''
    if not marker_start:
        return '', value
    body_end = retreat(marker_start, ' \t')
    _structure_stop(cancelled)
    if body_end == marker_start:
        return value, ''
    return value[:body_end], value[body_end:]


def _html_edge_paragraph(sections, start, *, cancelled):
    """Recover a single physical paragraph only when capture reproduces its spans.

    Retained sections have no capture-mode field. Test both supported modes,
    without modifying saved structure or interpreting an unproven literal as prose.
    A standalone line-ending slice (or document edge) is required on each side.
    """
    from .translation_literals import LINE_BREAK_CHARACTERS, inline_parts

    breaks = tuple(LINE_BREAK_CHARACTERS)
    if start and (sections[start - 1]['kind'] != 'literal'
                  or not sections[start - 1]['text'].endswith(breaks)):
        return None
    end = start
    while end < len(sections):
        _structure_stop(cancelled)
        item = sections[end]
        if (item['kind'] not in ('paragraph', 'literal')
                or any(char in item['text'] for char in breaks)):
            break
        end += 1
    if end <= start + 1:
        return None
    if end < len(sections):
        boundary = sections[end]
        if (boundary['kind'] != 'literal'
                or boundary['text'].strip(LINE_BREAK_CHARACTERS)):
            return None
    pieces = sections[start:end]
    if (pieces[0]['kind'] != 'literal' and pieces[-1]['kind'] != 'literal'
            or not any(item['kind'] == 'paragraph' for item in pieces)):
        return None
    expected = tuple((item['kind'] == 'literal', item['text']) for item in pieces)
    source = ''.join(item['text'] for item in pieces)
    for period, marks, wrapped, suffix in ((True, True, True, True), (True, True, True, False),
                                               (True, True, False, False),
                                               (True, False, False, False), (False, False, False, False)):
        for markdown in (False, True):
            try:
                actual = inline_parts(source, cancelled=cancelled, markdown=markdown,
                                      identifier_sentence_period=period, identifier_sentence_marks=marks,
                                      identifier_wrapped_marks=wrapped, identifier_wrapped_suffix=suffix)
            except ValueError:
                # Historical receipts can exceed a newer scanner allowance.
                # Keep their original export layout rather than reject the export.
                continue
            if actual == expected:
                _structure_stop(cancelled)
                return end, {'kind': 'paragraph', 'level': 0, 'text': source,
                             'translated': ''.join(item['translated'] for item in pieces)}
    return None


def _html_paragraph_ranges(sections, *, cancelled, fenced=None):
    """Prove paragraph spans by replaying the complete capture in each mode.

    Only complete source-bound rows participate. A retained page is replayed
    separately, with the original Markdown fence carry; page separators and
    terminal line endings never become paragraph content. Saved structures
    from another capture grammar keep the conservative historical renderer.
    Current and four historical punctuation-policy replays are bounded passes, avoiding
    rescanning every suffix of a code block.
    """
    if not sections or any('origin' not in row for row in sections):
        return {}
    pages = []
    cursor = 0
    retained = any(row['origin'] is not None for row in sections)
    if not retained:
        pages.append((0, len(sections)))
    else:
        while cursor < len(sections):
            _structure_stop(cancelled)
            first = cursor
            origin = sections[first]['origin']
            if origin is None:
                separator = sections[first]
                if (separator['kind'] != 'literal' or separator['level'] != 0
                        or separator['text'] != '\n\n'):
                    return {}
                # Empty retained pages can leave leading, consecutive or
                # trailing separators. Keep those rows outside every replay;
                # skipping an empty page must not change its carried fence.
                cursor += 1
                continue
            if origin['start'] != 0:
                return {}
            offset = 0
            while cursor < len(sections) and sections[cursor]['origin'] is not None:
                _structure_stop(cancelled)
                row = sections[cursor]
                current = row['origin']
                if (current['ordinal'] != origin['ordinal']
                        or current['location'] != origin['location']
                        or current['start'] != offset
                        or current['end'] != offset + len(row['text'])):
                    return {}
                offset = current['end']
                cursor += 1
            pages.append((first, cursor))

    proven = []
    proven_fences = []
    for markdown in (False, True):
        for period, marks, wrapped, suffix in ((True, True, True, True), (True, True, True, False),
                                               (True, True, False, False),
                                               (True, False, False, False), (False, False, False, False)):
            ranges = set()
            fences = set()
            fence = None
            for first, last in pages:
                _structure_stop(cancelled)
                pieces = sections[first:last]
                source = ''.join(row['text'] for row in pieces)
                captured_ranges = []
                captured_fences = []
                try:
                    replay, fence = _blocks(source, markdown=markdown, cancelled=cancelled,
                        initial_fence=fence, paragraph_ranges=captured_ranges,
                        fence_ranges=captured_fences,
                        identifier_sentence_period=period, identifier_sentence_marks=marks,
                        identifier_wrapped_marks=wrapped, identifier_wrapped_suffix=suffix)
                except ValueError:
                    # A newer capture allowance must not invalidate old receipts.
                    break
                if [(row['kind'], row['level'], row['text']) for row in replay] != [
                        (row['kind'], row['level'], row['text']) for row in pieces]:
                    break
                fences.update((first + start, first + end) for start, end in captured_fences)
                for start, end in captured_ranges:
                    _structure_stop(cancelled)
                    kinds = {row['kind'] for row in replay[start:end]}
                    if end > start + 1 and kinds == {'paragraph', 'literal'}:
                        ranges.add((first + start, first + end))
            else:
                proven.append(ranges)
                proven_fences.append(fences)
    _structure_stop(cancelled)
    if not proven:
        return {}
    if fenced is not None:
        fenced.update(set.intersection(*proven_fences))
    return dict(set.intersection(*proven))


def _html_sections(sections, *, cancelled, semantic=False):
    """Rejoin proven inline prose and ATX heading slices for HTML only."""
    from .translation_html import inline_code_html

    def decorate(combined, pieces):
        if semantic:
            markup = inline_code_html(pieces, cancelled=cancelled)
            if markup is not None:
                combined['inline_html'] = markup
        return combined

    fenced = {}
    paragraphs = _html_paragraph_ranges(sections, cancelled=cancelled,
                                        fenced=fenced if semantic else None)
    cursor = 0
    while cursor < len(sections):
        _structure_stop(cancelled)
        row = sections[cursor]
        fence_end = fenced.get(cursor)
        if fence_end is not None:
            pieces = sections[cursor:fence_end]
            if all(item['kind'] == 'literal' and item['translated'] == item['text'] for item in pieces):
                _structure_stop(cancelled)
                source = ''.join(item['text'] for item in pieces)
                body = ''.join(item['text'] for item in pieces[1:-1])
                yield {'kind': 'literal', 'level': 0, 'text': source, 'translated': source,
                       'inline_html': '<code>' + html.escape(body) + '</code>'}
                cursor = fence_end
                continue
        end = paragraphs.get(cursor)
        if end is not None:
            pieces = sections[cursor:end]
            yield decorate({'kind': 'paragraph', 'level': 0,
                            'text': ''.join(item['text'] for item in pieces),
                            'translated': ''.join(item['translated'] for item in pieces)}, pieces)
            cursor = end
            continue
        edge = _html_edge_paragraph(sections, cursor, cancelled=cancelled)
        if edge is not None:
            end, combined = edge
            yield decorate(combined, sections[cursor:end])
            cursor = end
            continue
        # An exact literal protected inside one paragraph is not a block.
        # Rejoin internal literal runs bracketed by prose on the same
        # physical line; do not cross fences, headings, or page separators.
        if row['kind'] == 'paragraph':
            breaks = tuple('\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029')
            end = cursor + 1
            while end < len(sections) and not sections[end - 1]['text'].endswith(breaks):
                scan = end
                while scan < len(sections) and sections[scan]['kind'] == 'literal':
                    _structure_stop(cancelled)
                    if any(char in sections[scan]['text'] for char in breaks):
                        break
                    scan += 1
                if (scan == end or scan >= len(sections)
                        or sections[scan]['kind'] != 'paragraph'
                        or sections[scan]['text'].startswith(breaks)):
                    break
                end = scan + 1
            if end > cursor + 1:
                _structure_stop(cancelled)
                pieces = sections[cursor:end]
                yield {'kind': 'paragraph', 'level': 0,
                       'text': ''.join(item['text'] for item in pieces),
                       'translated': ''.join(item['translated'] for item in pieces)}
                cursor = end
                continue
        yield row
        match = (re.fullmatch(r'[ ]{0,3}(#{1,6})[ \t]+', row['text'])
                 if row['kind'] == 'literal' and (not cursor or
                     sections[cursor - 1]['text'].endswith(('\r', '\n'))) else None)
        cursor += 1
        if match is None:
            continue
        level = len(match[1])
        end = cursor
        source = []
        while end < len(sections):
            _structure_stop(cancelled)
            item = sections[end]
            if ('\r' in item['text'] or '\n' in item['text'] or
                    item['kind'] not in ('literal', 'heading') or
                    (item['kind'] == 'heading' and item['level'] != level)):
                break
            source.append(item['text'])
            end += 1
        # Capture emits a separate line ending (or reaches the end of the document).
        # Do not reinterpret arbitrary persisted structures lacking that boundary.
        if end < len(sections) and not sections[end]['text'].startswith(('\r', '\n')):
            continue
        body, _ = _heading_body(''.join(source), cancelled=cancelled)
        boundary, size = cursor, 0
        while boundary < end and size + len(sections[boundary]['text']) <= len(body):
            _structure_stop(cancelled)
            size += len(sections[boundary]['text'])
            boundary += 1
        if size != len(body) or boundary == cursor:
            continue
        # Plain historical headings retain their previous rendering and receipt layout.
        if boundary == cursor + 1 and sections[cursor]['kind'] == 'heading':
            continue
        pieces = sections[cursor:boundary]
        yield decorate({'kind': 'heading', 'level': level, 'text': body,
                        'translated': ''.join(item['translated'] for item in pieces)}, pieces)
        cursor = boundary


def export_structure(document, receipts, *, cancelled=lambda: False, splitter=None,
                     source_language=None, target_language=None):
    # Language tags describe the selected direction, not a linguistic quality
    # assessment. Automatic source detection can vary per chunk; do not guess.
    tagged = source_language is not None or target_language is not None
    if tagged:
        from .translation_local import language
        source_language = language(source_language, auto=True)
        target_language = language(target_language)

    def lang_attr(value):
        return ' lang="' + html.escape(value, quote=True) + '"' if tagged else ''

    result = section_results(document, receipts, cancelled=cancelled, splitter=splitter)
    _structure_stop(cancelled)
    payload = {'schema': 'carr-structured-translation-export/1', 'documents': result,
               'source_is_immutable': True, 'quotation_authority': False}
    lines = ['<!doctype html><html' + lang_attr('en') + '><head><meta charset="utf-8"><title>Translation derivative</title>'
             '</head><body><p>Machine translation derivative; original source retained.</p>']
    for item in result:
        _structure_stop(cancelled)
        lines.append('<article><h1' + lang_attr('') + '>' + html.escape(item['title']) + '</h1>')
        for section in _html_sections(item['sections'], cancelled=cancelled, semantic=True):
            _structure_stop(cancelled)
            if section['kind'] == 'literal':
                # Literal Markdown markers and blank lines are retained exactly
                # in JSON/text; do not turn their contents into executable HTML.
                tag = 'pre'
            else:
                tag = 'h' + str(section['level']) if section['kind'] == 'heading' else 'p'
            literal = section['kind'] == 'literal'
            translated_lang = '' if literal else target_language
            original_lang = '' if literal or source_language == 'auto' else source_language
            lines.append('<section' + lang_attr(translated_lang) + '><' + tag + '>'
                         + (section['inline_html'] if 'inline_html' in section else html.escape(section['translated']))
                         + '</' + tag + '><details'
                         + lang_attr('en') + '><summary>Original</summary><pre'
                         + lang_attr(original_lang) + '>' + html.escape(section['text'])
                         + '</pre></details></section>')
        lines.append('</article>')
    lines.append('</body></html>')
    _structure_stop(cancelled)
    data = canonical(payload) + '\n'
    _structure_stop(cancelled)
    rendered = '\n'.join(lines)
    _structure_stop(cancelled)
    return {'structured-translation.json': data, 'structured-bilingual.html': rendered}

def validate_historical_sources(db, document, *, cancelled=lambda: False):
    """Bind retained lineage to sealed historical pages during complete backup.

    This accepts archived workspaces and old sealed revisions as history. It
    does not open a runtime, grant source access or rebind remote approval.
    """
    from ..reader.legacy_reading import validate_anchor, validate_anchor_database
    if cancelled():
        raise InterruptedError('Translation source snapshot cancelled.')
    validate_structure(document, cancelled=cancelled)
    for item in document['documents']:
        if cancelled():
            raise InterruptedError('Translation source snapshot cancelled.')
        context = item['context']
        if context is None:
            continue
        value = ''.join(section['text'] for section in item['sections'])
        anchor = validate_anchor(context['source_anchor'], value)
        if cancelled():
            raise InterruptedError('Translation source snapshot cancelled.')
        validate_anchor_database(db, anchor, cancelled=cancelled)
        if cancelled():
            raise InterruptedError('Translation source snapshot cancelled.')
        row = db.execute(
            'SELECT author,title,volume,edition_label FROM source_metadata '
            'WHERE workspace=? AND edition=? AND revision=?',
            (anchor.workspace, anchor.edition, anchor.revision)).fetchone()
        metadata = None if row is None else dict(zip(('author', 'title', 'volume', 'edition'), row))
        if (metadata != context['source_metadata']
                or item['title'] != (metadata['title'] or 'Unknown title')):
            raise ValueError('Retained translation metadata differs from its sealed source.')
        for position in anchor.positions:
            if cancelled():
                raise InterruptedError('Translation source snapshot cancelled.')
            expected = value[position.start:position.end]
            size = db.execute(
                'SELECT length(raw),typeof(raw) FROM page WHERE revision=? AND ordinal=?',
                (anchor.revision, position.ordinal)).fetchone()
            if size is None or size[1] != 'text' or size[0] != len(expected):
                raise ValueError('Retained translation page bytes differ from their sealed source.')
            if cancelled():
                raise InterruptedError('Translation source snapshot cancelled.')
            row = db.execute('SELECT raw FROM page WHERE revision=? AND ordinal=?',
                             (anchor.revision, position.ordinal)).fetchone()
            if row is None or row[0] != expected:
                raise ValueError('Retained translation page bytes differ from their sealed source.')
    if cancelled():
        raise InterruptedError('Translation source snapshot cancelled.')
