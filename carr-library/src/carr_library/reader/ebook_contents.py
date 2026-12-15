"""Additive EPUB contents over the existing sealed section-reader contract.

Older imports keep their original settings and expose only chapter starts.
New imports retain the legacy chapters/alternatives fields and add a bounded
contents descriptor. Neither route reparses originals or grants quotation
approval. Every visit rechecks scope, the active revision and retained bytes.
"""
from hashlib import sha256
import json
import re

from ..catalog.membership import Catalog
from ..catalog.read_views import get_edition
from ..citations.anchors import Identity
from ..extract.epub_ordered import MAX_TEXT
from ..ingest.pipeline import canonical
from ..research.topic_tree import TopicTree
from .ebook import _chapters as _legacy_chapters
from .ebook import _metadata_text, _section_row


ADAPTER = 'epub-spine-v1'
MAX_SETTINGS = 4 * 1024 * 1024
MAX_NAVIGATION = 2 * 1024 * 1024
MAX_ITEMS = 2000
_DIGEST = re.compile('[0-9a-f]{64}')


def _check_cancelled(cancelled):
    if not callable(cancelled):
        raise ValueError('A cancellation callback is required.')
    if cancelled():
        raise InterruptedError('Reading the electronic book was cancelled.')


def _label(value, *, empty=False, limit=4096):
    if (not _metadata_text(value, limit)
            or (not empty and not value.strip())):
        raise ValueError('Invalid electronic-book contents label.')
    return value


def _labels(values, *, limit=4096, cancelled=lambda: False):
    checked = []
    for item in values:
        _check_cancelled(cancelled)
        checked.append(_label(item, limit=limit))
    _check_cancelled(cancelled)
    return checked


def _warnings(value, *, limit=1000, cancelled=lambda: False):
    if not isinstance(value, (list, tuple)) or len(value) > limit:
        raise ValueError('Invalid electronic-book extraction warnings.')
    return _labels(value, limit=1024, cancelled=cancelled)


def _descriptions(entries, *, cancelled=lambda: False):
    # Keep authored alternatives separate from the extracted quotation text.
    descriptions = []
    for _, text in entries:
        _check_cancelled(cancelled)
        if text.strip():
            descriptions.append(text)
    _check_cancelled(cancelled)
    return descriptions


def _navigation(value, *, cancelled=lambda: False):
    """Validate controls and offsets; the persisted byte bound is separate."""
    _check_cancelled(cancelled)
    if (not isinstance(value, dict) or type(value.get('version')) is not int
            or value['version'] != 1):
        raise ValueError('Unsupported electronic-book contents version.')
    records = value.get('chapters')
    if not isinstance(records, list) or not 1 <= len(records) <= 1000:
        raise ValueError('Invalid electronic-book chapter count.')
    total, navigation_count, chapters = 0, 0, []
    for ordinal, record in enumerate(records, 1):
        _check_cancelled(cancelled)
        if (not isinstance(record, dict) or type(record.get('ordinal')) is not int
                or record['ordinal'] != ordinal or type(record.get('linear')) is not bool
                or type(record.get('characters')) is not int or record['characters'] < 0
                or not isinstance(record.get('text_sha256'), str)
                or not _DIGEST.fullmatch(record['text_sha256'])):
            raise ValueError('Invalid electronic-book chapter descriptor.')
        total += record['characters']
        if total > MAX_TEXT:
            raise ValueError('Electronic-book text exceeds its budget.')
        headings = record.get('headings', [])
        descriptions = record.get('image_descriptions', [])
        if (not isinstance(headings, list) or not isinstance(descriptions, list)
                or len(descriptions) > 10000):
            raise ValueError('Invalid electronic-book heading or image-description list.')
        navigation_count += len(headings)
        if navigation_count > MAX_ITEMS:
            raise ValueError('Electronic-book navigation exceeds its budget.')
        checked_headings = []
        for heading in headings:
            _check_cancelled(cancelled)
            if (not isinstance(heading, dict) or type(heading.get('offset')) is not int
                    or not 0 <= heading['offset'] <= record['characters']
                    or type(heading.get('level')) is not int or not 1 <= heading['level'] <= 6):
                raise ValueError('Invalid electronic-book heading location.')
            checked_headings.append(dict(title=_label(heading.get('title')),
                                         offset=heading['offset'], level=heading['level']))
        chapters.append(dict(ordinal=ordinal, title=_label(record.get('title')),
            member=_label(record.get('member')), linear=record['linear'],
            characters=record['characters'], text_sha256=record['text_sha256'],
            headings=checked_headings, warnings=_warnings(record.get('warnings', []), cancelled=cancelled),
            image_descriptions=_labels(descriptions, cancelled=cancelled)))

    def links(rows, *, grouping=False):
        nonlocal navigation_count
        if not isinstance(rows, list):
            raise ValueError('Invalid electronic-book navigation list.')
        navigation_count += len(rows)
        if navigation_count > MAX_ITEMS:
            raise ValueError('Electronic-book navigation exceeds its budget.')
        checked = []
        for row in rows:
            _check_cancelled(cancelled)
            if (not isinstance(row, dict) or type(row.get('depth', 0)) is not int
                    or not 0 <= row.get('depth', 0) <= 64
                    or type(row.get('heading_only', False)) is not bool):
                raise ValueError('Invalid electronic-book navigation depth or heading.')
            title = _label(row.get('title'))
            if row.get('heading_only', False):
                if not grouping or row.get('ordinal') is not None or row.get('offset') is not None:
                    raise ValueError('A contents heading cannot supply a chapter location.')
                checked.append(dict(title=title, ordinal=None, offset=None,
                                    depth=row.get('depth', 0), heading_only=True))
                continue
            ordinal, offset = row.get('ordinal'), row.get('offset')
            if (type(ordinal) is not int or not 1 <= ordinal <= len(chapters)
                    or type(offset) is not int
                    or not 0 <= offset <= chapters[ordinal - 1]['characters']):
                raise ValueError('Electronic-book contents point outside their chapter.')
            checked.append(dict(title=title, ordinal=ordinal, offset=offset,
                                depth=row.get('depth', 0)))
        return checked

    toc = links(value.get('toc', []), grouping=True)
    page_hints = links(value.get('page_hints', []))
    if navigation_count > MAX_ITEMS:
        raise ValueError('Electronic-book navigation exceeds its budget.')
    hints = value.get('metadata_hints', {})
    if not isinstance(hints, dict):
        raise ValueError('Invalid electronic-book metadata hints.')
    metadata = {}
    for key in ('titles', 'creators', 'languages', 'identifiers', 'publishers'):
        _check_cancelled(cancelled)
        items = hints.get(key, [])
        if not isinstance(items, (list, tuple)) or len(items) > 100:
            raise ValueError('Invalid electronic-book metadata hint values.')
        metadata[key] = _labels(items, cancelled=cancelled)
    _check_cancelled(cancelled)
    return dict(version=1, chapters=chapters, toc=toc, page_hints=page_hints,
                metadata_hints=metadata,
                # Legacy settings permit 1000 warnings; the honest fallback
                # adds one local notice without changing that stored contract.
                warnings=_warnings(value.get('warnings', []), limit=1001, cancelled=cancelled))


def _alternatives(values):
    if not isinstance(values, list) or len(values) > 10000:
        raise ValueError('Invalid electronic-book image alternatives.')
    checked, previous = [], 0
    for value in values:
        if (not isinstance(value, dict) or value.get('kind') != 'image_alt'
                or type(value.get('image_index')) is not int or value['image_index'] <= previous):
            raise ValueError('Invalid electronic-book image alternative identity.')
        text = _label(value.get('text'), empty=True)
        previous = value['image_index']
        checked.append(dict(kind='image_alt', image_index=previous, text=text))
    return checked


def extraction_settings(extracted):
    """Retain canonical section settings and add hash-bound contents metadata."""
    records = extracted.get('records') if isinstance(extracted, dict) else None
    if not isinstance(records, list) or not 1 <= len(records) <= 1000:
        raise ValueError('Invalid electronic-book extraction records.')
    provenance = extracted.get('provenance')
    if (not isinstance(provenance, dict) or not isinstance(provenance.get('asset_sha256'), str)
            or not _DIGEST.fullmatch(provenance['asset_sha256'])):
        raise ValueError('Invalid electronic-book source provenance.')
    locators, alternatives, chapters = [], [], []
    for ordinal, record in enumerate(records, 1):
        if not isinstance(record, dict):
            raise ValueError('Invalid electronic-book extraction record.')
        raw, locator = record.get('raw_text'), record.get('logical_locator')
        if (not isinstance(raw, str) or '\x00' in raw
                or sha256(raw.encode('utf-8')).hexdigest() != record.get('text_sha256')
                or record.get('physical_index') is not None
                or record.get('printed_label') is not None
                or record.get('printed_label_verified', False) is not False):
            raise ValueError('Electronic-book extraction text or logical location changed.')
        if (not isinstance(locator, dict) or type(locator.get('spine_index')) is not int
                or locator['spine_index'] != ordinal or type(locator.get('linear')) is not bool):
            raise ValueError('Invalid electronic-book spine location.')
        title = _label(locator.get('title'), empty=True)
        member = _label(locator.get('href'))
        locators.append(dict(locator))
        entries = _alternatives(record.get('alternatives', []))
        alternatives.append(entries)
        chapters.append(dict(ordinal=ordinal, title=title or f'Section {ordinal}',
            member=member, linear=locator['linear'], characters=len(raw),
            text_sha256=record['text_sha256'], headings=record.get('headings', []),
            warnings=record.get('warnings', []),
            image_descriptions=_descriptions([(item['image_index'], item['text']) for item in entries])))
    warnings = _warnings(extracted.get('warnings', []))
    ebook = _navigation(dict(version=1, chapters=chapters, toc=extracted.get('toc', []),
        page_hints=extracted.get('page_hints', []), metadata_hints=extracted.get('metadata_hints', {}),
        warnings=warnings))
    if len(canonical(ebook).encode('utf-8')) > MAX_NAVIGATION:
        raise ValueError('Electronic-book contents exceed the navigation budget.')
    settings = canonical(dict(adapter=ADAPTER, kind='logical_segment', provenance=provenance,
        chapters=locators, alternatives=alternatives, warnings=warnings, ebook=ebook))
    if len(settings.encode('utf-8')) > MAX_SETTINGS:
        raise ValueError('Electronic-book extraction settings exceed the storage budget.')
    return settings


def _page_shapes(db, revision, count, *, cancelled=lambda: False):
    _check_cancelled(cancelled)
    rows = db.execute('SELECT ordinal,physical,printed,verified,length(raw),digest,typeof(raw),instr(raw,char(0)) '
        'FROM page WHERE revision=? ORDER BY ordinal LIMIT 1001', (revision,)).fetchall()
    _check_cancelled(cancelled)
    if len(rows) != count:
        raise ValueError('Electronic-book chapters differ from their sealed extraction.')
    total, shapes = 0, []
    for ordinal, row in enumerate(rows, 1):
        _check_cancelled(cancelled)
        position, physical, printed, verified, characters, digest, kind, nul = tuple(row)
        if (type(position) is not int or position != ordinal or physical is not None
                or printed is not None or type(verified) is not int or verified != 0
                or kind != 'text' or nul != 0 or type(characters) is not int or characters < 0
                or not isinstance(digest, str) or not _DIGEST.fullmatch(digest)):
            raise ValueError('Invalid electronic-book stored chapter identity.')
        total += characters
        if total > MAX_TEXT:
            raise ValueError('Electronic-book text exceeds its budget.')
        shapes.append((ordinal, None, None, 0, characters, digest))
    _check_cancelled(cancelled)
    return tuple(shapes)


def _fallback(chapters, warnings, descriptions, shapes, *, cancelled=lambda: False):
    """Describe only stored chapter starts; do not reconstruct missing anchors."""
    records = []
    for chapter, entries, shape in zip(chapters, descriptions, shapes):
        _check_cancelled(cancelled)
        records.append(dict(ordinal=chapter.position, title=chapter.title, member=chapter.resource,
            linear=chapter.linear, characters=shape[4], text_sha256=shape[5], headings=[],
            warnings=[], image_descriptions=_descriptions(entries, cancelled=cancelled)))
    warnings = list(warnings)
    if 'embedded_contents_unavailable' not in warnings:
        warnings.append('embedded_contents_unavailable')
    return _navigation(dict(version=1, chapters=records,
        toc=[dict(title=chapter.title, ordinal=chapter.position, offset=0, depth=0)
             for chapter in chapters], page_hints=[], metadata_hints={}, warnings=warnings), cancelled=cancelled)


def _selected(app, db, workspace, edition, revision, *, authorized_topic, cancelled):
    _check_cancelled(cancelled)
    if authorized_topic is not None:
        TopicTree(db, workspace)._visible(authorized_topic)
    _check_cancelled(cancelled)
    view = get_edition(Catalog(db, workspace), edition)
    _check_cancelled(cancelled)
    row = db.execute("SELECT r.id,r.asset,CASE WHEN typeof(r.config)='text' "
        "AND instr(r.config,char(0))=0 AND length(CAST(r.config AS BLOB))<=? "
        "THEN r.config END AS config,a.mime FROM active x "
        'JOIN revision r ON r.id=x.revision AND r.workspace=x.workspace AND r.edition=x.edition '
        'JOIN sealed s ON s.revision=r.id JOIN catalog_asset a ON a.digest=r.asset '
        'WHERE x.workspace=? AND x.edition=?', (MAX_SETTINGS, workspace, edition)).fetchone()
    _check_cancelled(cancelled)
    if row is None or row['mime'] != 'application/epub+zip' or row['asset'] != view.asset:
        raise ValueError('Select an imported EPUB book in Books and Collections first.')
    if revision is not None and revision != row['id']:
        raise ValueError('The electronic-book revision changed. Open its contents again.')
    config = row['config']
    if not isinstance(config, str) or len(config.encode('utf-8')) > MAX_SETTINGS:
        raise ValueError('Electronic-book extraction settings have changed.')
    try:
        settings = json.loads(config)
    except (ValueError, RecursionError):
        raise ValueError('Electronic-book extraction settings are unreadable.') from None
    if not isinstance(settings, dict) or settings.get('adapter') != ADAPTER:
        raise ValueError('Unsupported electronic-book extraction settings.')
    identity = Identity(workspace, edition, row['asset'], row['id'])
    # Reuse the accepted canonical schema and deterministic sealed-baseline
    # proof. Its UUID metadata revisions remain valid without rewriting them.
    legacy = _legacy_chapters(db, identity, cancelled=cancelled)
    if legacy is None:
        raise ValueError('Unsupported electronic-book extraction settings.')
    chapters, warnings, descriptions, baseline = legacy
    _check_cancelled(cancelled)
    app._retained_source(db, workspace, identity, cancelled=cancelled)
    shapes = _page_shapes(db, identity.revision, len(chapters), cancelled=cancelled)
    if baseline != identity.revision and _page_shapes(
            db, baseline, len(chapters), cancelled=cancelled) != shapes:
        raise ValueError('Electronic-book chapters differ from their original extraction.')
    if 'ebook' in settings:
        _check_cancelled(cancelled)
        try:
            size = len(canonical(settings['ebook']).encode('utf-8'))
        except (UnicodeError, RecursionError) as exc:
            raise ValueError('Electronic-book contents are unreadable.') from exc
        if size > MAX_NAVIGATION:
            raise ValueError('Electronic-book contents exceed the navigation budget.')
        book = _navigation(settings['ebook'], cancelled=cancelled)
        if len(book['chapters']) != len(chapters) or book['warnings'] != list(warnings):
            raise ValueError('Electronic-book contents differ from their section index.')
        for record, chapter, entries in zip(book['chapters'], chapters, descriptions):
            _check_cancelled(cancelled)
            if (record['ordinal'], record['title'], record['member'], record['linear'],
                    record['image_descriptions']) != (
                    chapter.position, chapter.title, chapter.resource, chapter.linear,
                    _descriptions(entries, cancelled=cancelled)):
                raise ValueError('Electronic-book contents differ from their section index.')
    else:
        book = _fallback(chapters, warnings, descriptions, shapes, cancelled=cancelled)
    expected = tuple((record['ordinal'], None, None, 0, record['characters'], record['text_sha256'])
                     for record in book['chapters'])
    if shapes != expected:
        raise ValueError('Electronic-book chapters differ from their sealed extraction.')
    _check_cancelled(cancelled)
    return dict(book, workspace=workspace, edition_id=edition, revision=identity.revision,
                asset_sha256=identity.asset_sha256, title=view.title or 'Untitled EPUB',
                authors=list(view.authors), verified=False), baseline


def open_ebook(app, workspace, edition, *, authorized_topic=None, cancelled=lambda: False):
    """Read contents or an honest chapter-only fallback for an older import."""
    _check_cancelled(cancelled)
    with app.read(workspace) as db:
        book, _ = _selected(app, db, workspace, edition, None,
                           authorized_topic=authorized_topic, cancelled=cancelled)
    _check_cancelled(cancelled)
    return book


def read_chapter(app, workspace, edition, revision, ordinal, *, authorized_topic=None,
                 cancelled=lambda: False):
    """Return exact stored text; never mint an Anchor or quotation approval."""
    _check_cancelled(cancelled)
    if type(ordinal) is not int:
        raise ValueError('Choose a valid electronic-book chapter.')
    with app.read(workspace) as db:
        book, baseline = _selected(app, db, workspace, edition, revision,
                                   authorized_topic=authorized_topic, cancelled=cancelled)
        if not 1 <= ordinal <= len(book['chapters']):
            raise ValueError('Choose a valid electronic-book chapter.')
        _check_cancelled(cancelled)
        row = _section_row(db, revision, ordinal)
        _check_cancelled(cancelled)
        chapter = book['chapters'][ordinal - 1]
        if (row is None or row[0] is None or len(row[0]) != chapter['characters']
                or row[2] is not None or row[3] is not None or type(row[4]) is not int or row[4] != 0
                or sha256(row[0].encode('utf-8')).hexdigest() != chapter['text_sha256']
                or row[1] != chapter['text_sha256']):
            raise ValueError('The extracted chapter text has changed.')
        if baseline != revision:
            _check_cancelled(cancelled)
            original = _section_row(db, baseline, ordinal)
            _check_cancelled(cancelled)
            if original is None or type(original[4]) is not int or tuple(original) != tuple(row):
                raise ValueError('The extracted chapter differs from its original extraction.')
        _check_cancelled(cancelled)
        result = dict(chapter, raw_text=row[0], revision=revision, verified=False)
    _check_cancelled(cancelled)
    return result
