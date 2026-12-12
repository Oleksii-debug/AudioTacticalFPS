"""Fixed passive Word transport and a thin adapter to the current CSL owner.

This module uses the existing local-file, create-only publication and native
process owners. It contains no independent citation engine or resource catalog.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import sys

from ..audio import jobs
from ..audio.capture_process import run_process, wait_for_cleanup
from ..audio.capture_types import AudioBudget, AudioCancelled, AudioCleanupPending
from ..operations._state import local_path, regular, atomic_json as _publish_json
from . import csl
from .word_records import (
    MAX_BYTES, MAX_CLUSTERS, MAX_REFERENCES, canonical, parse_json, require,
    exact, identity, digest, text, validate_interchange,
)

_UPSTREAM_SHA256 = '34906d835c9d38b21ad4cbc20c7c247917225df5caa48ff09019b2000aa68b8f'


def read_json_snapshot(path, *, max_bytes=MAX_BYTES):
    """Use the current held-descriptor reader and decode only inert Word JSON."""
    require(type(max_bytes) is int and 1 <= max_bytes <= MAX_BYTES,
            'Invalid Word transport byte budget.')
    raw = jobs.read_json_bytes(local_path(path, exists=True), limit=max_bytes)
    return parse_json(raw), sha256(raw).hexdigest()


def atomic_json(path, value):
    """Bound the exact current serializer before create-only publication."""
    canonical(value)
    require(len(jobs._json_bytes(value)) <= MAX_BYTES, 'The Word record exceeds its byte allowance.')
    return _publish_json(path, value)


def worker_environment():
    environment = os.environ.copy()
    for name in tuple(environment):
        if name.casefold() in ('pythonpath', 'pythonhome', 'pythonstartup',
                               'pythonexecutable', '__pyvenv_launcher__'):
            environment.pop(name)
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    return environment


@dataclass(frozen=True)
class CitationRequest:
    reference_id: str
    locator: str | None = None
    label: str = 'page'
    locator_verified: bool = False
    prefix: str = ''
    suffix: str = ''
    suppress_author: bool = False


@dataclass(frozen=True)
class CitationCluster:
    items: tuple[CitationRequest, ...]
    id: str
    note_index: int | None = None


def _budget(seconds=30):
    return csl.RenderBudget(max_records=MAX_REFERENCES, max_citations=MAX_CLUSTERS,
        max_input_bytes=MAX_BYTES, max_output_bytes=MAX_BYTES,
        memory_bytes=csl.RenderBudget().memory_bytes, cpu_seconds=seconds)


def _style_value(style):
    if type(style) is csl.CustomStyle:
        selected = csl._checked_custom_style(style)
        return {'id': selected.info.id, 'sha256': selected.sha256,
                'source': selected.source.decode('utf-8')}
    require(type(style) is str, 'Choose an installed citation style or a captured custom CSL style.')
    selected = next((item for item in csl.available_styles() if item.id == style), None)
    require(selected is not None, 'Choose the existing installed citation style.')
    return {'id': style, 'sha256': csl._HASHES['styles/' + selected.filename], 'source': None}


def _read_style(value):
    exact(value, ('id', 'sha256', 'source'), 'Word CSL style')
    if value['source'] is None:
        require(_style_value(value['id']) == value, 'The selected installed CSL style changed.')
        return value['id']
    require(type(value['source']) is str, 'The captured CSL style must be plain XML text.')
    selected = csl.load_custom_style(value['source'])
    require(_style_value(selected) == value, 'The captured custom CSL style changed.')
    return selected


def _clusters(values, records, *, note_style):
    require(type(values) in (list, tuple) and len(values) <= MAX_CLUSTERS,
            'Too many Word citation clusters.')
    result = []
    for cluster in values:
        require(type(cluster) is CitationCluster, 'Use a typed Word citation cluster.')
        identity(cluster.id, 'citation ID')
        require(type(cluster.items) is tuple and 1 <= len(cluster.items) <= 100,
                'Word citation items must be bounded.')
        items, evidence = [], []
        for request in cluster.items:
            require(type(request) is CitationRequest, 'Use a typed Word citation item.')
            text(request.reference_id, 'reference ID', 256)
            require(type(request.locator_verified) is bool and type(request.suppress_author) is bool,
                    'Citation verification flags must be boolean.')
            item = {'id': request.reference_id}
            if request.locator is not None:
                text(request.locator, 'verified locator', 200)
                text(request.label, 'locator label', 40)
                require(request.locator_verified, 'Verify the pinpoint against its source first.')
                item.update(locator=request.locator, label=request.label)
            for key in ('prefix', 'suffix'):
                value = text(getattr(request, key), key, 1000, empty=True)
                if value:
                    item[key] = value
            if request.suppress_author:
                item['suppress-author'] = True
            items.append(item)
            evidence.append({'reference_id': request.reference_id,
                             'locator_verified': True if request.locator is not None else None})
        result.append({'id': cluster.id, 'items': items, 'note_index': cluster.note_index,
                       'locator_evidence': evidence})
    bare = [{key: row[key] for key in ('id', 'items', 'note_index')} for row in result]
    # The same current validation used by saved DOCX regeneration determines
    # allowed item fields, duplicate-reference policy and actual note contexts.
    normalized, _, contexts, _ = csl._clusters(
        bare, records, {row['id'] for row in records}, _budget(), note_style=note_style)
    for row, items, context in zip(result, normalized, contexts, strict=True):
        row['items'] = items
        row['note_index'] = context['note_index'] or None
    return result


class _SafeHTML(HTMLParser):
    # This is a conservative passive-text projection, not a browser. Keep
    # non-citation containers in the suppression stack even when a Python
    # release classifies them as RAWTEXT. Script/style remain raw text; their
    # contents are not parsed as nested HTML. Preserve other parser defaults.
    _suppressed = frozenset(('script', 'style', 'iframe', 'object', 'head',
                             'title', 'template', 'noembed', 'noframes', 'noscript'))
    CDATA_CONTENT_ELEMENTS = tuple(
        tag for tag in HTMLParser.CDATA_CONTENT_ELEMENTS
        if tag not in ('iframe', 'object', 'head', 'title', 'template',
                       'noembed', 'noframes', 'noscript'))

    _allowed = frozenset(('i', 'em', 'b', 'strong', 'u', 'sup', 'sub'))
    _void = frozenset(('area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
                       'link', 'meta', 'param', 'source', 'track', 'wbr'))

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.plain, self.stack = [], [], []
        self.blocked = []
        self.blocked_counts = {}

    def handle_starttag(self, tag, attrs):
        # The HTML hidden attribute suppresses the entire element regardless
        # of its value. Do not equate aria-hidden (accessibility metadata)
        # with visual hiding. A void element cannot open a suppression scope.
        hidden = any(k == 'hidden' for k, _ in attrs)
        if tag not in self._void and (tag in self._suppressed or hidden or tag in self.blocked_counts):
            # Track same-tag descendants even when only their ancestor is
            # hidden; their closing tags must not expose the remaining text.
            self.blocked.append(tag)
            self.blocked_counts[tag] = self.blocked_counts.get(tag, 0) + 1
        if self.blocked or hidden:
            return
        if tag in self._allowed:
            self.parts.append('<' + tag + '>')
            self.stack.append((tag, tag))
        elif tag == 'span' and any(k == 'style' and re.fullmatch(r'\s*font-variant:\s*small-caps;?\s*', v or '') for k, v in attrs):
            self.parts.append('<span style="font-variant:small-caps">')
            self.stack.append(('span', 'span'))
        elif tag == 'span':
            # Keep transparent spans in the nesting stack: their end tag must
            # not close an enclosing recognized small-caps span.
            self.stack.append(('span', None))
        elif tag == 'br':
            self.parts.append('<br>')
            self.plain.append('\n')
        elif tag == 'div' and any(k == 'class' and v == 'csl-right-inline' for k, v in attrs):
            # Numeric CSL bibliographies put their label and body into adjacent
            # divs. Preserve that separation in plain text and native Word runs.
            if self.plain and not self.plain[-1][-1:].isspace():
                self.parts.append(' ')
                self.plain.append(' ')

    def handle_endtag(self, tag):
        if self.blocked:
            # Only the matching innermost active element ends suppression.
            # A stray closing tag must not expose hidden citation content.
            if tag == self.blocked[-1]:
                self.blocked.pop()
                self.blocked_counts[tag] -= 1
                if not self.blocked_counts[tag]:
                    del self.blocked_counts[tag]
            return
        if self.stack and tag == self.stack[-1][0]:
            _, rendered = self.stack.pop()
            if rendered is not None:
                self.parts.append('</' + rendered + '>')

    def handle_data(self, data):
        if not self.blocked:
            self.parts.append(escape(data, quote=False))
            self.plain.append(data)


def safe_markup(value: str) -> tuple[str, str]:
    parser = _SafeHTML()
    parser.feed(text(value, 'Formatted citation', 2_000_000, empty=True, multiline=True))
    parser.close()
    while parser.stack:
        _, rendered = parser.stack.pop()
        if rendered is not None:
            parser.parts.append('</' + rendered + '>')
    return ''.join(parser.plain).strip(), ''.join(parser.parts).strip()


def _provenance():
    raw = jobs.read_json_bytes(csl._ROOT / '_vendor_citeproc' / 'UPSTREAM.json', limit=16384)
    require(sha256(raw).hexdigest() == _UPSTREAM_SHA256,
            'The installed citation provenance changed; repair the application.')
    manifest = parse_json(raw)
    source = manifest['processor']
    processor = {'name': 'citeproc-js', 'version': csl.PROCESSOR_REPORTED_VERSION,
        'package_version': csl.PROCESSOR_PACKAGE_VERSION,
        'revision': source['git_revision'], 'sha256': csl._HASHES['_vendor_citeproc/citeproc.js'],
        'source': source['url'], 'license': source['license'], 'chosen_license': 'CPAL-1.0'}
    return manifest, processor


def _format_payload(payload):
    """Run only in the fixed formatting child, using the one current CSL engine."""
    exact(payload, ('schema', 'references', 'style', 'locale', 'clusters', 'cpu_seconds'),
          'Word formatting request')
    require(payload['schema'] == 'resonance-word-format/1', 'Unsupported Word formatting request.')
    seconds = payload['cpu_seconds']
    require(type(seconds) in (int, float) and 0.1 <= seconds <= 30,
            'Word formatting needs a finite allowance of at most 30 seconds.')
    style = _read_style(payload['style'])
    budget = _budget(seconds)
    references, _, _ = csl._records(payload['references'], budget)
    require(references == payload['references'], 'The reviewed references changed during formatting.')
    clusters = payload['clusters']
    require(type(clusters) is list and len(clusters) <= MAX_CLUSTERS, 'Too many Word citations.')
    # Reuse the wire validator before the engine sees cluster content.
    restored = []
    for cluster in clusters:
        exact(cluster, ('id', 'items', 'note_index', 'locator_evidence'), 'Word formatting cluster')
        require(type(cluster['items']) is list and type(cluster['locator_evidence']) is list
                and len(cluster['items']) == len(cluster['locator_evidence']),
                'Word locator evidence is incomplete.')
        requests = []
        for item, evidence in zip(cluster['items'], cluster['locator_evidence'], strict=True):
            require(type(item) is dict and set(item) <= {
                'id', 'locator', 'label', 'prefix', 'suffix', 'suppress-author'} and 'id' in item,
                'Unsupported Word citation item.')
            exact(evidence, ('reference_id', 'locator_verified'), 'Word locator evidence')
            require(evidence['reference_id'] == item['id']
                    and evidence['locator_verified'] is (True if 'locator' in item else None),
                    'The reviewed locator evidence changed.')
            requests.append(CitationRequest(item['id'], item.get('locator'), item.get('label', 'page'),
                'locator' in item, item.get('prefix', ''), item.get('suffix', ''),
                item.get('suppress-author', False)))
        restored.append(CitationCluster(tuple(requests), cluster['id'], cluster['note_index']))
    info = style.info if type(style) is csl.CustomStyle else next(
        item for item in csl.available_styles() if item.id == style)
    require(_clusters(restored, references, note_style=info.kind == 'note') == clusters,
            'The Word citation contexts changed during formatting.')
    result = csl.render(references, style=style, locale=payload['locale'],
        citations=[{key: row[key] for key in ('id', 'items', 'note_index')} for row in clusters],
        output='html', budget=budget)
    require(result.citation_ids == tuple(row['id'] for row in clusters)
            and result.note_indices == tuple(row['note_index'] or 0 for row in clusters),
            'The current CSL engine returned different citation contexts.')
    manifest, processor = _provenance()
    style_identity = {'id': result.style.id, 'title': result.style.title, 'kind': result.style.kind,
        'sha256': result.style_sha256,
        'source': 'Explicit local CSL snapshot' if result.custom_style else
            'https://github.com/' + manifest['styles']['repo'] + '/blob/'
            + manifest['styles']['revision'] + '/' + result.style.filename,
        'license': 'User-supplied; review the selected style rights' if result.custom_style else
            manifest['styles']['license']}
    bibliography, rendered = [], []
    for ids, markup in zip(result.entry_ids, result.entries, strict=True):
        plain, html = safe_markup(markup)
        bibliography.append({'reference_ids': list(ids), 'text': plain, 'html': html})
    for cluster, markup in zip(clusters, result.citations, strict=True):
        plain, html = safe_markup(markup)
        rendered.append({'cluster_id': cluster['id'],
            'reference_ids': [item['id'] for item in cluster['items']], 'text': plain,
            'html': html, 'note_index': cluster['note_index']})
    data = {'schema': 1, 'references': references, 'clusters': clusters, 'locale': result.locale,
        'style': style_identity, 'processor': processor, 'attribution': result.attribution,
        # Current CSL exposes text and inline typography, not paragraph-layout
        # parameters. Do not invent them or carry stale settings from another style.
        'bibliography_parameters': {}, 'bibliography': bibliography, 'citations': rendered,
        'warnings': list(result.warnings)}
    return validate_interchange(data)


def format_protocol(directory, request_digest):
    root = local_path(directory, exists=True)
    before = regular(root, directory=True)
    payload, actual = read_json_snapshot(root / 'format-request.json')
    require(actual == digest(request_digest), 'The exact Word formatting request changed.')
    result = _format_payload(payload)
    after = regular(local_path(root, exists=True), directory=True)
    require((before.st_dev, before.st_ino) == (after.st_dev, after.st_ino),
            'The Word formatting directory changed.')
    atomic_json(root / 'format-result.json', result)
    return 0


def render_interchange(references, *, style, locale, citations, directory,
                       cancelled=lambda: False, timeout=30):
    require(type(timeout) in (int, float) and 0.1 <= timeout <= 30,
            'Word formatting needs a finite allowance of at most 30 seconds.')
    if cancelled():
        raise InterruptedError('Word formatting cancelled.')
    selected = _style_value(style)
    info = style.info if type(style) is csl.CustomStyle else next(
        item for item in csl.available_styles() if item.id == style)
    rows, _, _ = csl._records(references, _budget(timeout))
    clusters = _clusters(citations, rows, note_style=info.kind == 'note')
    payload = {'schema': 'resonance-word-format/1', 'references': rows, 'style': selected,
        'locale': locale, 'clusters': clusters, 'cpu_seconds': timeout}
    root = local_path(directory, exists=True)
    before = regular(root, directory=True)
    atomic_json(root / 'format-request.json', payload)
    _, request_sha = read_json_snapshot(root / 'format-request.json')
    try:
        run_process([str(Path(sys.executable).absolute()), '-I', '-B',
                     str(Path(__file__).with_name('word_worker.py')), '--format', request_sha],
            cwd=root, env=worker_environment(), cancelled=cancelled, owned_tree=True,
            budget=AudioBudget(timeout=timeout, max_output_bytes=192 * 1024**2,
                max_log_bytes=64 * 1024, reserve_disk_bytes=16 * 1024**2,
                max_inputs=1, threads=1, max_staging_files=16), watch=(root,))
    except AudioCleanupPending as error:
        wait_for_cleanup(error)
        raise
    except AudioCancelled as error:
        raise InterruptedError('Word formatting cancelled.') from error
    if cancelled():
        raise InterruptedError('Word formatting cancelled.')
    after = regular(local_path(root, exists=True), directory=True)
    require((before.st_dev, before.st_ino) == (after.st_dev, after.st_ino),
            'The Word formatting directory changed.')
    saved, saved_sha = read_json_snapshot(root / 'format-request.json')
    require(saved_sha == request_sha and saved == payload, 'The reviewed formatting request changed.')
    result, _ = read_json_snapshot(root / 'format-result.json')
    validate_interchange(result)
    _, processor = _provenance()
    require(result['references'] == rows and result['clusters'] == clusters
            and result['locale'] == locale and result['style']['sha256'] == selected['sha256']
            and result['style']['id'] == selected['id'] and result['style']['kind'] == info.kind
            and result['processor'] == processor and result['attribution'] == csl.ATTRIBUTION,
            'The formatting reply differs from the current reviewed request.')
    return result
