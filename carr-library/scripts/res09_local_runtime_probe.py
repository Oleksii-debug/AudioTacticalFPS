#!/usr/bin/env python3
"""Opt-in real loopback translation acceptance; synthetic input, no model installation.

The endpoint must already be running. This verifies the application path, not
server weight identity, server egress, linguistic quality, Windows or NVDA.
"""
import argparse
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic


FIXTURES = {
    'en': ('# Research note\n\nOlena paid 42 euros at the bank. We sat on the river bank.\n\n'
           '"The castle has a lock," she said. The term is resonance. The door was not locked.\n\n'
           '```text\nKEEP_LITERAL_42 &amp;\n```\n',
           'The sample contains 17 observations. Kyiv is named in the source; '
           'the technical term resonance must remain consistent. ' * 60),
    'uk': ('# Наукова нотатка\n\nОлена сплатила 42 євро в банку. Ми сиділи на березі річки.\n\n'
           '«У замку є замок», — сказала вона. Термін — резонанс. Двері не були замкнені.\n\n'
           '```text\nKEEP_LITERAL_42 &amp;\n```\n',
           'Вибірка містить 17 спостережень. Київ названо в джерелі; '
           'технічний термін резонанс має залишатися послідовним. ' * 60),
}
FILES = frozenset({'original.txt', 'translated.txt', 'bilingual.txt',
                   'translation.narration.json', 'structured-bilingual.html',
                   'structured-translation.json'})
CHUNK_JOIN_POLICY = 'restore missing source whitespace at artificial chunk seams; stored receipts unchanged'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def origin(value):
    match = re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{0,4})', value)
    if not match or int(match[1]) > 65535:
        raise argparse.ArgumentTypeError('Use an explicit numeric IPv4 loopback origin and port.')
    return value


def digest(value):
    return sha256(value).hexdigest()


class NoCredentials:
    def get(self, *args, **kwargs):
        raise RuntimeError('Local acceptance must never retrieve credentials.')
    put = delete = get


class CountedTransport:
    """Count actual calls at the existing transport boundary, not text or secrets."""
    def __init__(self, transport, profile):
        require(profile.local and profile.provider == 'libretranslate-local', 'Expected a local translation profile.')
        self.endpoint = origin(profile.endpoint)
        self.profile_fingerprint = profile.fingerprint
        self.transport, self.calls, self.posts = transport, [], []
        self.discovery_responses, self.translation_responses = [], []

    def check_profile(self, profile):
        require(profile.local and profile.provider == 'libretranslate-local'
                and profile.endpoint == self.endpoint and profile.fingerprint == self.profile_fingerprint,
                'Unexpected local translation profile.')

    def get(self, profile, route, headers, **options):
        self.check_profile(profile)
        require(route == '/languages' and not headers, 'Unexpected discovery request.')
        self.calls.append('GET')
        raw = self.transport.get(profile, route, headers, **options)
        self.discovery_responses.append(discovery_evidence(raw))
        return raw

    def post(self, profile, route, payload, headers, **options):
        self.check_profile(profile)
        require(route == '/translate' and not headers, 'Unexpected translation request.')
        body = json.loads(payload)
        require(set(body) == {'q', 'source', 'target', 'format'} and body['format'] == 'text',
                'Unexpected local wire payload.')
        self.posts.append((digest(body['q'].encode()), body['source'], body['target']))
        self.calls.append('POST')
        raw = self.transport.post(profile, route, payload, headers, **options)
        self.translation_responses.append(response_evidence(raw))
        return raw


def _observed_json(raw):
    # Match the accepted UTF-8 BOM policy while keeping evidence decoding
    # independent of the production decoder. Ambiguous JSON is not evidence.
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate observed JSON field.')
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError('Non-finite observed JSON constant.')

    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique,
                      parse_constant=reject_constant)


def _wire_json(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= 1024 * 1024:
        raise ValueError('Observed response exceeds its wire budget.')
    return _observed_json(raw)


def _wire_text(value, maximum, *, empty=False):
    if (type(value) is not str or len(value) > maximum or '\x00' in value
            or (not empty and not value.strip())):
        raise ValueError('Invalid observed text.')
    return value.encode('utf-8', errors='strict')


def _wire_language(value):
    if (type(value) is not str or value.casefold() == 'auto'
            or not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,3}', value)):
        raise ValueError('Invalid observed language declaration.')
    return value


def response_evidence(raw):
    """Observe hashes for the probe's explicit pair, never auto-detection."""
    try:
        value = _wire_json(raw)
        if type(value) is not dict or set(value) != {'translatedText'}:
            raise ValueError('Invalid explicit-pair response shape.')
        text_hash = digest(_wire_text(value['translatedText'], 200000))
    except (UnicodeError, ValueError, TypeError, KeyError, RecursionError):
        text_hash = None
    return digest(raw), text_hash


def catalog_digest(rows):
    return digest(json.dumps(list(rows), ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False).encode('utf-8'))


def discovery_evidence(raw):
    """Independently validate the bounded wire catalog, retaining hashes only."""
    try:
        value = _wire_json(raw)
        if type(value) is not list or not 1 <= len(value) <= 1000:
            raise ValueError('Invalid discovery shape.')
        rows, codes, folded_codes, targets_seen = [], set(), set(), set()
        for row in value:
            if type(row) is not dict or set(row) != {'code', 'name', 'targets'}:
                raise ValueError('Invalid discovery row.')
            code = _wire_language(row['code'])
            _wire_text(row['name'], 512, empty=True)
            targets = row['targets']
            if type(targets) is not list or len(targets) > 1000:
                raise ValueError('Invalid target inventory.')
            checked = [_wire_language(target) for target in targets]
            if code.casefold() in folded_codes or len({target.casefold() for target in checked}) != len(checked):
                raise ValueError('Duplicate language or target.')
            codes.add(code)
            folded_codes.add(code.casefold())
            targets_seen.update(checked)
            rows.append({'language': code, 'name': row['name'], 'targets': checked})
        if not targets_seen <= codes:
            raise ValueError('Undeclared target language.')
        catalog_hash = catalog_digest(rows)
    except (UnicodeError, ValueError, TypeError, RecursionError):
        catalog_hash = None
    return digest(raw), catalog_hash


def verify_wire_responses(job, mask, responses, source, target):
    require((job['source_language'], job['target_language']) == (source, target),
            'Persisted language pair differs from the requested direction.')
    expected = [(row['response_sha256'], row['translation_sha256'])
                for row, remote in zip(job['receipts'], mask) if remote]
    require(len(mask) == len(job['receipts']) and len(responses) == len(expected)
            and responses == expected and all(text_hash is not None for _, text_hash in responses),
            'Accepted receipts do not match observed HTTP responses and translated text.')


def verify_discovery(cache, catalog, responses, operations, approval, profile):
    require(len(responses) == 1 and len(operations) == 1, 'Expected one observed discovery and ledger receipt.')
    row = operations[0]
    raw_hash, observed_catalog_hash = responses[0]
    require(observed_catalog_hash is not None and observed_catalog_hash == catalog_digest(catalog),
            'Returned language catalog differs from the observed HTTP response.')
    require(cache['profile_id'] == profile.id and cache['profile_fingerprint'] == profile.fingerprint
            and cache['endpoint'] == profile.endpoint and cache['model'] == profile.model
            and tuple(cache['languages']) == tuple(catalog)
            and cache['languages_sha256'] == observed_catalog_hash, 'Discovery cache differs from the selected profile or catalog.')
    require(cache['operation_id'] == row['id'] == row['job'] == approval.job_id
            and cache['request_hash'] == row['request_hash'] == approval.request_hashes[0]
            and cache['response_sha256'] == row['output_sha256'] == raw_hash
            and row['state'] == 'complete' and row['estimate_micros'] == 0,
            'Discovery evidence does not match the observed zero-budget request.')


def expect_rejected(action, snapshot, error, message):
    before = deepcopy(snapshot())
    try:
        action()
    except error as exc:
        require(message in str(exc), 'Wrong rejection reason: ' + type(exc).__name__)
    else:
        raise RuntimeError('Expected operation to be rejected.')
    require(snapshot() == before, 'Rejected operation changed accepted evidence or sent a request.')


def verify_receipts(parts, mask, accepted, job, operations, posts):
    require(len(parts) == len(mask) == len(job['receipts']), 'Incomplete job structure.')
    require(bool(accepted) and job['receipts'][:len(accepted)] == accepted, 'Accepted prefix changed.')
    require(posts == [(digest(part.encode()), job['source_language'], job['target_language'])
                      for part, remote in zip(parts, mask) if remote],
            'Translation requests were missing, repeated, reordered or used a different pair.')
    expected = {}
    for index, (part, remote, row) in enumerate(zip(parts, mask, job['receipts'])):
        require(row['index'] == index and row['source_sha256'] == digest(part.encode()), 'Source receipt mismatch.')
        require(row['translation_sha256'] == digest(row['text'].encode()), 'Output receipt mismatch.')
        if remote:
            op = row['operation_id']
            require(bool(op) and op not in expected, 'Missing or duplicate operation identity.')
            expected[op] = row
        else:
            require(row['text'] == part and row['operation_id'] is None, 'Literal fragment changed.')
    require(len(operations) == len(expected) and {row['id'] for row in operations} == set(expected),
            'Provider ledger has missing or extra operations.')
    for op in operations:
        row = expected[op['id']]
        require(op['state'] == 'complete' and op['job'] == job['id'] and op['estimate_micros'] == 0
                and op['request_hash'] == row['request_hash'] and op['output_sha256'] == row['response_sha256'],
                'Provider receipt does not match zero-budget accepted output.')


def verify_retained_sources(workspace, sources, structure):
    require(len(sources) == len(structure['documents']) == 2, 'Wrong retained-source selection.')
    evidence = []
    for (book, path, original), item in zip(sources, structure['documents']):
        expected = digest(original)
        anchor = item['context']['source_anchor']
        require(path.read_bytes() == original and book['asset'] == expected, 'Retained original bytes changed.')
        require(anchor['workspace'] == workspace and anchor['edition'] == book['edition']
                and anchor['asset_sha256'] == expected, 'Retained source anchor changed.')
        evidence.append(dict(edition=book['edition'], asset_sha256=expected))
    return evidence


def verify_structured_document(payload, structure, translated):
    require(payload['schema'] == 'carr-structured-translation-export/1'
            and payload['source_is_immutable'] is True and payload['quotation_authority'] is False,
            'Wrong structured provenance.')
    require(len(payload['documents']) == len(structure['documents']), 'Structured document count changed.')
    documents = []
    for actual, expected in zip(payload['documents'], structure['documents']):
        require({k: v for k, v in actual.items() if k != 'sections'} ==
                {k: v for k, v in expected.items() if k != 'sections'}, 'Structured source context changed.')
        require(len(actual['sections']) == len(expected['sections']), 'Structured section count changed.')
        for row, original in zip(actual['sections'], expected['sections']):
            require({k: v for k, v in row.items() if k != 'translated'} == original,
                    'Structured original section changed.')
            require(type(row['translated']) is str, 'Invalid structured derivative.')
            if original['kind'] == 'literal':
                require(row['translated'] == original['text'], 'Structured literal changed.')
        documents.append(''.join(row['translated'] for row in actual['sections']))
    require('\n\n'.join(documents).encode('utf-8') == translated, 'Structured derivative disagrees with accepted output.')


def _chunk_join_policy(report):
    # Historical exports retain their original raw-concatenation contract.
    # An explicit unknown/null policy must never silently select that fallback.
    if 'chunk_join_policy' not in report:
        return False
    require(report['chunk_join_policy'] == CHUNK_JOIN_POLICY, 'Unsupported exported chunk join policy.')
    return True


def _joined_section(parts, outputs):
    """Independent source-edge calculation; never call the product renderer."""
    result = []
    for index, output in enumerate(outputs):
        if (index and outputs[index - 1] and output
                and not outputs[index - 1][-1].isspace() and not output[0].isspace()):
            previous, following = parts[index - 1], parts[index]
            end, start = len(previous), 0
            while end and previous[end - 1].isspace():
                end -= 1
            while start < len(following) and following[start].isspace():
                start += 1
            result.append(previous[end:] + following[:start])
        result.append(output)
    return ''.join(result)


def _expected_export_translation(report, job, parts=None, section_parts=None):
    receipts = job['receipts']
    if not _chunk_join_policy(report):
        return ''.join(row['text'] for row in receipts)
    require(type(parts) in (tuple, list) and callable(section_parts),
            'Source chunk inventory and section splitter required for the exported join policy.')
    require(len(parts) == len(receipts) and all(type(part) is str for part in parts)
            and ''.join(parts) == job['source_text'] and len(job['source_text']) <= 2_000_000,
            'Export parts do not reconstruct the accepted source.')
    for index, (part, row) in enumerate(zip(parts, receipts)):
        require(type(row) is dict and type(row.get('index')) is int and row['index'] == index
                and row.get('source_sha256') == digest(part.encode())
                and type(row.get('text')) is str and len(row['text']) <= 200_000
                and row.get('translation_sha256') == digest(row['text'].encode()),
                'Export receipt order or source/output hash changed.')
    documents, cursor = [], 0
    for index, document in enumerate(job['structure']['documents']):
        if index:
            require(cursor < len(parts) and parts[cursor] == '\n\n'
                    and receipts[cursor]['text'] == '\n\n', 'Document separator changed.')
            cursor += 1
        sections = []
        for section in document['sections']:
            chunks = tuple(section_parts(section))
            end = cursor + len(chunks)
            require(''.join(chunks) == section['text'] and tuple(parts[cursor:end]) == chunks,
                    'Section source chunks changed.')
            outputs = [row['text'] for row in receipts[cursor:end]]
            if section['kind'] == 'literal':
                require(tuple(outputs) == chunks, 'Structured literal changed.')
            sections.append(_joined_section(chunks, outputs))
            cursor = end
        documents.append(''.join(sections))
    require(cursor == len(receipts), 'Unaccounted export receipts.')
    translated = '\n\n'.join(documents)
    require(len(translated) <= 8_000_000, 'Rendered translation exceeds its output budget.')
    return translated


def verify_export(folder, job, *, parts=None, section_parts=None):
    report = json.loads((folder / 'translation-provenance.json').read_text(encoding='utf-8'))
    original = job['source_text'].encode('utf-8')
    require((folder / 'original.txt').read_bytes() == original, 'Original export changed.')
    translated = _expected_export_translation(report, job, parts, section_parts).encode('utf-8')
    require((folder / 'translated.txt').read_bytes() == translated, 'Derivative export changed.')
    require(report['schema'] == 'carr-translation-export/4' and report['job_id'] == job['id']
            and report['source_sha256'] == digest(original) and report['documents'] == 2
            and report['source_language'] == job['source_language']
            and report['target_language'] == job['target_language']
            and report['quotation_authority'] is False and report['source_is_immutable'] is True
            and report['local_runtime_identity'] == 'not attested by the local API', 'Wrong provenance contract.')
    require(set(report['files']) == FILES, 'Missing or unexpected derivative file.')
    for name in FILES:
        require(digest((folder / name).read_bytes()) == report['files'][name], 'Derivative file hash mismatch: ' + name)
    payload = json.loads((folder / 'structured-translation.json').read_text(encoding='utf-8'))
    verify_structured_document(payload, job['structure'], translated)
    return report['files']


def _same_html_source_range(rows):
    """A rendered group cannot move across retained pages or source gaps."""
    if any('origin' not in row for row in rows):
        return False
    origins = [row['origin'] for row in rows]
    if all(origin is None for origin in origins):
        return True
    if any(type(origin) is not dict for origin in origins):
        return False
    return all(left['location'] == right['location']
               and left['ordinal'] == right['ordinal'] and left['end'] == right['start']
               for left, right in zip(origins, origins[1:]))


def _html_paragraph_group(rows):
    """Prove inline source spans without asking the product HTML renderer."""
    from carr_library.assistant.translation_literals import inline_parts
    if (not _same_html_source_range(rows)
            or any(row['kind'] not in ('paragraph', 'literal') for row in rows)
            or not any(row['kind'] == 'paragraph' for row in rows)
            or not any(row['kind'] == 'literal' for row in rows)
            or any(row['kind'] == 'literal' and not row['text'].strip() for row in rows)):
        return False
    source = ''.join(row['text'] for row in rows)
    expected = tuple((row['kind'] == 'literal', row['text']) for row in rows)
    for markdown in (False, True):
        # Source capture has no stored mode. Both documented lexical modes
        # remain candidates; the saved source partition must match exactly.
        lines = (re.findall(r'[^\r\n]*(?:\r\n|\r|\n|$)', source)
                 if markdown else source.splitlines(keepends=True))
        lines = [line for line in lines if line]
        if any(not line.strip() for line in lines):
            continue
        if markdown:
            blocked = False
            for line in lines:
                marker = re.match(r'^[ ]{0,3}(\x60{3,}|~{3,})', line)
                if (marker and (marker[1][0] == '~' or chr(96) not in line[marker.end():])
                        or re.match(r'^[ ]{0,3}#{1,6}(?:[ \t]+|(?=\r\n|\r|\n|$))', line)):
                    blocked = True
                    break
            if blocked:
                continue
        try:
            if inline_parts(source, markdown=markdown) == expected:
                return True
        except ValueError:
            continue
    return False


def _html_heading_group(sections, start, end, level):
    from carr_library.assistant.translation_literals import inline_parts
    if not start:
        return False
    prefix = sections[start - 1]
    match = re.fullmatch(r'[ ]{0,3}(#{1,6})[ \t]+', prefix['text'])
    if (prefix['kind'] != 'literal' or match is None or len(match[1]) != level
            or start > 1 and not sections[start - 2]['text'].endswith(('\r', '\n'))):
        return False
    rows = sections[start:end]
    if (not _same_html_source_range([prefix, *rows])
            or any(row['kind'] not in ('heading', 'literal')
                   or row['kind'] == 'heading' and row['level'] != level for row in rows)):
        return False
    source = ''.join(row['text'] for row in rows)
    if '\r' in source or '\n' in source:
        return False
    expected = tuple((row['kind'] == 'literal', row['text']) for row in rows)
    try:
        return inline_parts(source, markdown=True) == expected
    except ValueError:
        return False


def _current_expected_html_groups(sections, *, semantic_fences=True):
    """Derive exact display boundaries from source capture, never HTML output."""
    from carr_library.assistant.translation_structure import _blocks, _heading_body
    require(sections and all('origin' in row for row in sections),
            'Current structured HTML requires complete source capture.')
    pages = []
    if all(row['origin'] is None for row in sections):
        pages.append((0, len(sections)))
    else:
        cursor = 0
        while cursor < len(sections):
            row = sections[cursor]
            if row['origin'] is None:
                require(row['kind'] == 'literal' and row['level'] == 0 and row['text'] == '\n\n',
                        'Current structured HTML has an unbound page boundary.')
                cursor += 1
                continue
            start = cursor
            while cursor < len(sections) and sections[cursor]['origin'] is not None:
                cursor += 1
            rows = sections[start:cursor]
            require(rows[0]['origin']['start'] == 0 and _same_html_source_range(rows),
                    'Current structured HTML has a discontinuous retained page.')
            pages.append((start, cursor))
    candidates = []
    fence_candidates = []
    for markdown in (False, True):
        fence, groups, fenced = None, set(), set()
        for start, end in pages:
            rows = sections[start:end]
            source = ''.join(row['text'] for row in rows)
            ranges, fence_ranges = [], []
            try:
                captured, fence = _blocks(source, markdown=markdown, initial_fence=fence,
                                           paragraph_ranges=ranges, fence_ranges=fence_ranges)
            except ValueError:
                break
            signatures = lambda items: [(row['kind'], row['level'], row['text']) for row in items]
            if signatures(captured) != signatures(rows):
                break
            fenced.update((start + first, start + last) for first, last in fence_ranges)
            groups.update((start + first, start + last) for first, last in ranges
                          if last > first + 1
                          and {row['kind'] for row in rows[first:last]} == {'paragraph', 'literal'})
        else:
            candidates.append(groups)
            fence_candidates.append(fenced)
    require(candidates, 'Current structured HTML source capture profile is not qualified.')
    # Exact whole-page proof determines the modes. A local OR over isolated
    # spans must not restore a group that the complete source makes ambiguous.
    paragraphs = set.intersection(*candidates)
    result = {index: (index + 1, 'pre' if row['kind'] == 'literal' else
                      'h' + str(row['level']) if row['kind'] == 'heading' else 'p')
              for index, row in enumerate(sections)}
    result.update({start: (end, 'p') for start, end in paragraphs})
    for index, row in enumerate(sections):
        marker = re.fullmatch(r'[ ]{0,3}(#{1,6})[ \t]+', row['text'])
        if (row['kind'] != 'literal' or marker is None
                or index and not sections[index - 1]['text'].endswith(('\r', '\n'))):
            continue
        level, start = len(marker[1]), index + 1
        end = start
        while end < len(sections):
            item = sections[end]
            if ('\r' in item['text'] or '\n' in item['text']
                    or item['kind'] not in ('heading', 'literal')
                    or item['kind'] == 'heading' and item['level'] != level):
                break
            end += 1
        if end < len(sections) and not sections[end]['text'].startswith(('\r', '\n')):
            continue
        body, _ = _heading_body(''.join(item['text'] for item in sections[start:end]),
                                cancelled=lambda: False)
        stop, size = start, 0
        while stop < end and size + len(sections[stop]['text']) <= len(body):
            size += len(sections[stop]['text'])
            stop += 1
        if stop > start and size == len(body):
            result[start] = (stop, 'h' + str(level))
    if semantic_fences:
        result.update({start: (end, 'pre') for start, end in set.intersection(*fence_candidates)})
    return result


def _expected_inline_code_markup(rows, translated):
    """Independently bind semantic code to the exact admitted source rows.

    The canonical source scanner is shared; no product HTML renderer is used.
    Reconstruct escaped output by source offsets, never by scanning derivatives.
    """
    from bisect import bisect_right
    from html import escape
    from itertools import accumulate
    from carr_library.assistant.translation_literals import (
        LINE_BREAK_CHARACTERS, MAX_BACKTICK_RUNS, backtick_run_links, inline_parts,
    )
    plain = escape(''.join(translated))
    if not any(row['kind'] == 'literal' and chr(96) in row['text'] for row in rows):
        return plain
    source = ''.join(row['text'] for row in rows)
    signature = tuple((row['kind'] == 'literal', row['text']) for row in rows)
    policies = ((True, True, True, True), (True, True, True, False),
                (True, True, False, False), (True, False, False, False),
                (False, False, False, False))

    def matches(markdown):
        for period, marks, wrapped, suffix in policies:
            try:
                if inline_parts(source, markdown=markdown,
                        identifier_sentence_period=period, identifier_sentence_marks=marks,
                        identifier_wrapped_marks=wrapped, identifier_wrapped_suffix=suffix) == signature:
                    return True
            except ValueError:
                continue
        return False

    if matches(False) or not matches(True):
        return plain
    try:
        runs, next_run = backtick_run_links(source, check=lambda: None,
            run_limit=MAX_BACKTICK_RUNS, escaped_openings=True)
    except ValueError:
        return plain
    ends = list(accumulate(len(row['text']) for row in rows))
    starts = [0, *ends[:-1]]
    per_row = {}
    i = 0
    while i < len(runs):
        j = next_run[i]
        if j is None:
            i += 1
            continue
        first, body_start = runs[i]
        body_end, last = runs[j]
        prefix = first
        while prefix and source[prefix - 1] == '\\':
            prefix -= 1
        row_index = bisect_right(ends, first)
        if ((first - prefix) % 2 == 0 and last <= ends[row_index]
                and rows[row_index]['kind'] == 'literal'
                and translated[row_index] == rows[row_index]['text']
                and not any(ch in LINE_BREAK_CHARACTERS for ch in source[body_start:body_end])):
            per_row.setdefault(row_index, []).append((first, body_start, body_end, last))
        i = j + 1
    rendered = []
    for index, value in enumerate(translated):
        if index not in per_row:
            rendered.append(escape(value))
            continue
        cursor = starts[index]
        for first, body_start, body_end, last in per_row[index]:
            rendered.append(escape(source[cursor:first]))
            rendered.append('<code>' + escape(source[body_start:body_end]) + '</code>')
            cursor = last
        rendered.append(escape(source[cursor:ends[index]]))
    return ''.join(rendered)


def _verify_current_export_html(folder, job, payload, *, semantic_code=True, semantic_fences=True):
    """Read strict markup and bind each displayed group to saved source spans.

    This does not call export_structure, _html_sections, or any HTML grouping
    helper from the product. Shared source capture proves exact source spans
    only. Tags, languages, source ordering and derivative bytes are
    checked independently against the already validated checkpoint.
    """
    from html import escape, unescape
    section_pattern = re.compile(
        r'\n<section lang="(?P<language>[^"<]*)"><(?P<tag>p|pre|h[1-6])>'
        r'(?P<translated>(?:[^<]*<code>[^<]*</code>)*[^<]*)</(?P=tag)><details lang="en"><summary>Original</summary>'
        r'<pre lang="(?P<original_language>[^"<]*)">(?P<source>[^<]*)</pre></details></section>')
    value = (folder / 'structured-bilingual.html').read_bytes().decode('utf-8')
    prefix = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Translation derivative</title>'
              '</head><body><p>Machine translation derivative; original source retained.</p>')
    require(value.startswith(prefix), 'Current structured HTML document or language changed.')
    cursor = len(prefix)
    require(len(payload['documents']) == len(job['structure']['documents']),
            'Current structured HTML document inventory changed.')
    for item, source in zip(payload['documents'], job['structure']['documents']):
        heading = '\n<article><h1 lang="">' + escape(source['title']) + '</h1>'
        require(value.startswith(heading, cursor), 'Current structured HTML document title changed.')
        cursor += len(heading)
        sections = source['sections']
        require(len(item['sections']) == len(sections), 'Current structured HTML section inventory changed.')
        groups = _current_expected_html_groups(sections, semantic_fences=semantic_fences)
        start = 0
        while start < len(sections):
            match = section_pattern.match(value, cursor)
            require(match is not None, 'Current structured HTML markup changed.')
            original = unescape(match['source'])
            end, size = start, 0
            while end < len(sections) and size < len(original):
                size += len(sections[end]['text'])
                end += 1
            rows = sections[start:end]
            require(rows and ''.join(row['text'] for row in rows) == original
                    and match['source'] == escape(original),
                    'Current structured HTML source spans changed.')
            translated = [row['translated'] for row in item['sections'][start:end]]
            tag = match['tag']
            require(groups[start] == (end, tag),
                    'Current structured HTML changed a proven source group boundary.')
            fenced = semantic_fences and tag == 'pre' and len(rows) > 2
            expected_markup = ('<code>' + escape(''.join(row['text'] for row in rows[1:-1])) + '</code>'
                               if fenced else _expected_inline_code_markup(rows, translated)
                               if semantic_code and tag != 'pre' else escape(''.join(translated)))
            require(match['translated'] == expected_markup,
                    'Current structured HTML derivative or source-bound inline code changed.')
            if tag == 'pre':
                valid = (len(rows) == 1 and rows[0]['kind'] == 'literal'
                         or fenced and _same_html_source_range(rows)
                         and all(row['kind'] == 'literal' and row['text'] == part
                                 for row, part in zip(rows, translated)))
            elif tag == 'p':
                valid = (len(rows) == 1 and rows[0]['kind'] == 'paragraph'
                         or len(rows) > 1 and _html_paragraph_group(rows))
            else:
                level = int(tag[1])
                valid = (len(rows) == 1 and rows[0]['kind'] == 'heading' and rows[0]['level'] == level
                         or _html_heading_group(sections, start, end, level))
            require(valid, 'Current structured HTML crossed a paragraph, heading, literal or page boundary.')
            original_language = '' if tag == 'pre' or job['source_language'] == 'auto' else job['source_language']
            translated_language = '' if tag == 'pre' else job['target_language']
            require(match['language'] == escape(translated_language, quote=True)
                    and match['original_language'] == escape(original_language, quote=True),
                    'Current structured HTML source or target language changed.')
            cursor, start = match.end(), end
        require(value.startswith('\n</article>', cursor), 'Current structured HTML document boundary changed.')
        cursor += len('\n</article>')
    require(value[cursor:] == '\n</body></html>', 'Current structured HTML has unaccounted content.')


def verify_export_details(folder, job, parts, section_parts, *, html_profile='current'):
    """Independently bind every exported representation to accepted receipts.

    Historical untagged and pre-semantic grouped evidence must opt in to
    explicit historical profiles. Current exports never silently fall back.
    """
    require(html_profile in ('current', 'legacy', 'grouped-escaped', 'inline-code'),
            'Unsupported structured HTML verification profile.')
    from html import escape
    original = job['source_text']
    receipts = job['receipts']
    require(len(parts) == len(receipts) and ''.join(parts) == original,
            'Export parts do not reconstruct the accepted source.')
    report = json.loads((folder / 'translation-provenance.json').read_text(encoding='utf-8'))
    policy = _chunk_join_policy(report)
    translated = _expected_export_translation(report, job, parts, section_parts)
    require(report['structure_sha256'] == digest(json.dumps(job['structure'], ensure_ascii=False,
                sort_keys=True, separators=(',', ':'), allow_nan=False).encode())
            and report['chunks'] == [{k: v for k, v in row.items() if k != 'text'} for row in receipts]
            and all(report[key] == job['profile'][key] for key in ('provider', 'endpoint', 'model')),
            'Export provenance is not bound to accepted receipts and profile.')
    expected = 'MACHINE TRANSLATION DERIVATIVE; NOT SOURCE QUOTATION AUTHORITY\n\n' + '\n\n'.join(
        'ORIGINAL\n' + part + '\nTRANSLATION\n' + row['text'] for part, row in zip(parts, receipts))
    require((folder / 'bilingual.txt').read_bytes() == expected.encode(), 'Bilingual derivative changed.')
    narration = json.loads((folder / 'translation.narration.json').read_text(encoding='utf-8'))
    edits = [] if original == translated else [dict(start=0, end=len(original), before=original, after=translated,
        reason='Machine translation derivative; not a source quotation', substitutions=[])]
    require(narration == dict(kind='research-narration-draft', version=1,
        source_id='translation-source:' + digest(original.encode()), source_text=original,
        source_sha256=digest(original.encode()), reading_sha256=digest(translated.encode()), edits=edits),
        'Narration derivative or its source history changed.')
    payload = json.loads((folder / 'structured-translation.json').read_text(encoding='utf-8'))
    cursor = 0
    lines = ['<!doctype html><html><head><meta charset="utf-8"><title>Translation derivative</title>'
             '</head><body><p>Machine translation derivative; original source retained.</p>']
    for index, (item, source) in enumerate(zip(payload['documents'], job['structure']['documents'])):
        if index:
            require(parts[cursor] == '\n\n' and receipts[cursor]['text'] == '\n\n', 'Document separator changed.')
            cursor += 1
        lines.append('<article><h1>' + escape(source['title']) + '</h1>')
        for row, section in zip(item['sections'], source['sections']):
            chunks = tuple(section_parts(section))
            end = cursor + len(chunks)
            require(tuple(parts[cursor:end]) == chunks, 'Section source chunks changed.')
            outputs = [receipt['text'] for receipt in receipts[cursor:end]]
            expected = _joined_section(chunks, outputs) if policy else ''.join(outputs)
            require(row['translated'] == expected,
                    'Structured derivative moved across section boundaries.')
            cursor = end
            tag = 'pre' if section['kind'] == 'literal' else 'h' + str(section['level']) if section['kind'] == 'heading' else 'p'
            lines.append('<section><' + tag + '>' + escape(row['translated']) + '</' + tag +
                '><details><summary>Original</summary><pre>' + escape(section['text']) + '</pre></details></section>')
        lines.append('</article>')
    require(cursor == len(receipts), 'Unaccounted export receipts.')
    lines.append('</body></html>')
    if html_profile == 'legacy':
        require((folder / 'structured-bilingual.html').read_bytes() == '\n'.join(lines).encode(),
                'Structured HTML derivative changed.')
    else:
        _verify_current_export_html(folder, job, payload,
                                    semantic_code=html_profile in ('current', 'inline-code'),
                                    semantic_fences=html_profile == 'current')


def run(origin_url, model_label, output, *, quality_review=False):
    origin(origin_url)
    if quality_review:
        import res09_quality_cases as quality
    from carr_library.assistant.models import canonical
    from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
    from carr_library.assistant.translation_state import job_parts, job_splitter
    from carr_library.assistant.translation_structure import capture_library, source_text, section_parts
    from carr_library.application import LibraryApp
    from carr_library.providers import BudgetLedger, DirectTransport, ProfileStore, ProviderGateway, ProviderProfile

    from carr_library import providers
    from carr_library.assistant import (translation, translation_state, translation_structure,
                                        translation_local, translation_literals)
    module_hashes = {module.__name__: digest(Path(module.__file__).read_bytes()) for module in
                     (providers, translation, translation_state, translation_structure, translation_local, translation_literals)}
    module_hashes['res09_local_runtime_probe'] = digest(Path(__file__).read_bytes())
    if quality_review:
        module_hashes[quality.__name__] = digest(Path(quality.__file__).read_bytes())
    output = output.absolute()
    output.mkdir(mode=0o700)  # Never overwrite prior evidence.
    results = []
    with TemporaryDirectory(prefix='res09-runtime-probe-') as temporary:
        root = Path(temporary).resolve()
        source_app = LibraryApp(root)
        vault = NoCredentials()
        profiles = ProfileStore(root / 'api-connections.json', vault)
        profile = profiles.save(ProviderProfile('res09-probe', 'Explicit local test', 'libretranslate-local',
                                               origin_url, model_label, ('translation',), local=True))
        transport = CountedTransport(DirectTransport(), profile)
        def reopen():
            return TranslationService(root, profiles=ProfileStore(root / 'api-connections.json', vault),
                gateway=ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'), vault=vault, transport=transport))
        service = reopen()
        discovery_approval = language_approval(profile)
        catalog = service.refresh_languages(profile, approval=discovery_approval)
        require(transport.calls == ['GET'], 'Unexpected discovery transport traffic.')
        discovery_cache = json.loads(service.jobs.cache_path(profile).read_text(encoding='utf-8'))
        verify_discovery(discovery_cache, catalog, transport.discovery_responses,
                         service.gateway.ledger.report(discovery_approval.job_id), discovery_approval, profile)
        for source, target in (('en', 'uk'), ('uk', 'en')):
            started = monotonic()
            workspace = source_app.create_workspace('Synthetic RES09 ' + source)
            sources, selection = [], []
            texts = FIXTURES[source]
            if quality_review:
                texts = (texts[0] + '\n' + quality.render_cases(source), texts[1])
            for title, text in zip(('Synthetic note', 'Synthetic long document'), texts):
                book = source_app.add_text(workspace, title, text)
                sources.append((book, source_app.assets.resolve(book['asset']), text.encode('utf-8')))
                selection.append(dict(workspace=workspace, edition=book['edition'], first=1, last=None, kind='document'))
            structure = capture_library(source_app, selection, markdown=True)
            retained = verify_retained_sources(workspace, sources, structure)
            literal = ''.join(section['text'] for item in structure['documents']
                              for section in item['sections'] if section['kind'] == 'literal')
            require('KEEP_LITERAL_42 &amp;' in literal, 'Synthetic fenced code was not captured as literal.')
            original = source_text(structure)
            baseline = transport.calls.count('POST')
            response_baseline = len(transport.translation_responses)
            known = {row['language'] for row in catalog}
            missing = next(f'zz-{i:04d}' for i in range(1001) if f'zz-{i:04d}' not in known)
            expect_rejected(lambda: service.preview(profile, original, source, missing, structure=structure),
                            lambda: (service.list(), transport.calls, transport.posts), ValueError, 'declared supported')
            preview = service.preview(profile, original, source, target, structure=structure)
            require(preview['calls'] >= 2 and preview['estimated_cost'] == '0', 'Probe must exercise multiple zero-budget calls.')
            identity = service.submit(profile, original, source, target, structure=structure,
                approval=translation_approval(profile, original, source, target, 0, structure=structure))
            require(transport.calls.count('POST') == baseline, 'Preview or submit transmitted text.')
            # Cancel only at the durable progress boundary, never while the HTTP
            # response is in flight: the transport itself consults cancelled().
            stop = False
            def progress(*args):
                nonlocal stop
                if transport.calls.count('POST') > baseline:
                    stop = True
            paused = service.resume(identity, cancelled=lambda: stop, progress=progress)
            require(paused['status'] == 'paused', 'Expected a durable paused job after the first actual request.')
            accepted = deepcopy(service.jobs.load(identity)['receipts'])
            require(sum(row['operation_id'] is not None for row in accepted) == 1, 'Pause did not retain exactly one provider receipt.')
            service = reopen()
            def snapshot():
                saved = service.jobs.load(identity)
                return (saved['receipts'], saved['pending'], service.charge_report(identity)['operations'],
                        transport.calls, transport.posts)
            # Negative controls are confined to the isolated temporary library.
            # Changing a profile label is not a change to the actual model weights.
            changed_label = 'RES09-negative-model' if model_label != 'RES09-negative-model' else 'RES09-other-model'
            profiles.save(replace(profile, model=changed_label))
            try:
                expect_rejected(lambda: service.resume(identity), snapshot, PermissionError, 'changed or was disconnected')
            finally:
                profiles.save(profile)
            cache = json.loads(service.jobs.cache_path(profile).read_text(encoding='utf-8'))
            changed = deepcopy(cache)
            for row in changed['languages']:
                if row['language'] == source:
                    row['targets'].remove(target)
            changed['languages_sha256'] = digest(canonical(changed['languages']).encode())
            service.jobs.save_cache(profile, changed)
            try:
                expect_rejected(lambda: service.resume(identity), snapshot, ValueError, 'local language inventory changed')
            finally:
                service.jobs.save_cache(profile, cache)
            require(service.resume(identity)['status'] == 'complete', 'Reopened job did not finish.')
            calls = list(transport.calls)
            require(service.resume(identity)['status'] == 'complete' and transport.calls == calls, 'Completed job repeated a request.')
            job = service.jobs.load(identity)
            require(job['source_text'] == original and job['structure'] == structure, 'Persisted source changed.')
            parts, mask = job_parts(job)
            posts = transport.posts[baseline:]
            verify_receipts(parts, mask, accepted, job, service.charge_report(identity)['operations'], posts)
            verify_wire_responses(job, mask, transport.translation_responses[response_baseline:], source, target)
            folder = output / (source + '-' + target)
            service.export(identity, folder)
            require(verify_retained_sources(workspace, sources, job['structure']) == retained, 'Retained source identity changed.')
            split_section = lambda section: section_parts(section, splitter=job_splitter(job))
            files = verify_export(folder, job, parts=parts, section_parts=split_section)
            verify_export_details(folder, job, parts, split_section)
            quality_file = None
            if quality_review:
                payload = json.loads((folder / 'structured-translation.json').read_text(encoding='utf-8'))
                quality_sections = payload['documents'][0]['sections']
                require(''.join(row['text'] for row in quality_sections) ==
                        FIXTURES[source][0] + '\n' + quality.render_cases(source),
                        'Quality source prefix or frozen corpus changed.')
                review = quality.collect_review(quality_sections, source)
                path = output / ('quality-review-' + source + '-' + target + '.json')
                with path.open('x', encoding='utf-8') as stream:
                    json.dump(review, stream, ensure_ascii=False, indent=2, allow_nan=False)
                    stream.write('\n')
                quality_file = dict(path=path.name, sha256=digest(path.read_bytes()), cases=len(review['cases']))
            results.append(dict(direction=source+'-'+target, source_sha256=digest(original.encode()),
                                source_characters=len(original), posts=len(posts), accepted_before_resume=1,
                                observed_response_sha256=[raw for raw, _ in transport.translation_responses[response_baseline:]],
                                retained_sources=retained,
                                negative_controls=['absent_direction', 'changed_profile_label', 'synthetic_changed_cached_inventory'],
                                files=files, elapsed_seconds=round(monotonic()-started, 3)))
            if quality_file is not None:
                results[-1]['quality_review'] = quality_file
        require(transport.calls.count('GET') == 1, 'Unexpected repeated language discovery.')
    report = dict(schema='res09-local-runtime-probe/1', status='APPLICATION_PATH_PASS',
                  directions=results, endpoint=origin_url, model_label=model_label, module_sha256=module_hashes,
                  discovery_response_sha256=transport.discovery_responses[0][0],
                  observed_catalog_sha256=transport.discovery_responses[0][1],
                  model_identity='NOT_ATTESTED', actual_model_inference='NOT_INDEPENDENTLY_ATTESTED',
                  server_egress='NOT_RUN', linguistic_quality='NOT_RUN', rights='REVIEW_REQUIRED', nvda='NOT_RUN')
    with (output / 'runtime-evidence.json').open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', required=True, type=origin)
    parser.add_argument('--model-label', required=True, help='Operator label, NOT weight attestation.')
    parser.add_argument('--output', required=True, type=Path, help='New evidence directory; must not exist.')
    parser.add_argument('--allow-loopback', action='store_true', required=True, help='Send only the embedded synthetic fixtures.')
    parser.add_argument('--quality-review', action='store_true',
                        help='Include frozen bilingual synthetic cases; emit review sheets, not a quality verdict.')
    args = parser.parse_args(argv)
    print(json.dumps(run(args.origin, args.model_label, args.output, quality_review=args.quality_review),
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
