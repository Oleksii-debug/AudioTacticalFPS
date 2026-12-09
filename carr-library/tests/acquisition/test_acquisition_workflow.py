"""Actual scoped SQLite, retained PDF, source history and backup round trips.

Provider bytes and the transfer boundary are synthetic; parsing, author order,
scope authorization, native PDF import, references and backup are production.
No public endpoint or private source is contacted by this suite.
"""
from dataclasses import replace
import errno
from hashlib import sha256
import io
import json
from pathlib import Path

import pytest

from carr_library.application import LibraryApp
from carr_library.acquisition.service import AcquisitionService
from carr_library.acquisition.transport import DownloadInfo
from carr_library.library_backup import restore_backup
from carr_library.research.academic_library import AcademicLibrary


DOI = '10.5555/synthetic-acquisition'
SOURCE = 'https://open.example.org/author-manuscript.pdf'


def crossref(**changes):
    record = {'DOI': DOI, 'title': ['Synthetic railway study'], 'type': 'journal-article',
        'author': [{'given': 'Olena', 'family': 'Shevchenko'}, {'name': 'Synthetic Academy'}],
        'published': {'date-parts': [[2026, 5, 3]]}, 'container-title': ['Synthetic Review'],
        'volume': '7', 'issue': '2', 'page': '101-115', 'publisher': 'Synthetic Publisher',
        'URL': 'https://doi.org/' + DOI}
    record.update(changes)
    return json.dumps({'status': 'ok', 'message-type': 'work', 'message': record}).encode()


def unpaywall(**changes):
    location = {'url': SOURCE, 'url_for_pdf': SOURCE,
        'url_for_landing_page': 'https://open.example.org/article',
        'license': 'cc-by', 'version': 'acceptedVersion', 'host_type': 'repository'}
    record = {'doi': DOI, 'title': 'Synthetic railway study', 'is_oa': True,
        'year': 2026, 'genre': 'journal-article', 'best_oa_location': location,
        'oa_locations': [location], 'z_authors': [{'given': 'Olena', 'family': 'Shevchenko'}]}
    record.update(changes)
    return json.dumps(record).encode()


def pdf_bytes():
    from reportlab.pdfgen.canvas import Canvas
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    canvas.drawString(72, 700, 'Synthetic public research preserves source wording.')
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


class Transfers:
    def __init__(self):
        self.requests = []
        self.downloads = []
        self.permissions = []
        self.payloads = {'crossref': crossref(), 'unpaywall': unpaywall()}
        self.pdf = None
        self.on_download = lambda: None

    def __call__(self, permission):
        self.permissions.append(permission)
        owner = self

        class Transfer:
            def __call__(self, request, *, cancelled):
                assert permission.allowed is True and permission.purpose == 'metadata'
                assert not cancelled()
                owner.requests.append(request)
                return owner.payloads[request.provider]

            def download(self, url, stream, *, cancelled):
                assert permission.allowed is True and permission.purpose == 'download'
                assert not cancelled()
                owner.downloads.append(url)
                data = owner.pdf if owner.pdf is not None else pdf_bytes()
                stream.write(data)
                owner.on_download()
                return DownloadInfo(url, sha256(data).hexdigest(), len(data), 'application/pdf')
        return Transfer()


@pytest.fixture
def sample(tmp_path):
    app = LibraryApp(tmp_path / 'private-library')
    workspace = app.create_workspace('Академічні джерела')
    transfers = Transfers()
    app._acquisition_service = AcquisitionService(app, transport_factory=transfers)
    return app, workspace, transfers


def lookup(app, workspace, *, oa=False):
    return app.lookup_doi(workspace, DOI, online_allowed=True,
        providers=('crossref', 'unpaywall') if oa else ('crossref',),
        unpaywall_email='synthetic-contact@example.org' if oa else '')


def references(app, workspace):
    with app.read(workspace) as db:
        return AcademicLibrary(db, workspace).list()


def test_lookup_requires_consent_and_never_reads_or_transmits_private_source(sample):
    app, workspace, transfers = sample
    app.add_text(workspace, 'PRIVATE TITLE', 'PRIVATE SOURCE THAT MUST NEVER LEAVE')
    with pytest.raises(PermissionError):
        app.lookup_doi(workspace, DOI)
    assert transfers.permissions == transfers.requests == []
    preview = lookup(app, workspace)
    assert preview.doi == DOI and preview.metadata.title == 'Synthetic railway study'
    assert references(app, workspace) == ()
    assert 'PRIVATE' not in repr(transfers.requests)
    assert len(transfers.requests) == 1
    assert not preview.cached
    cached = lookup(app, workspace)
    assert cached.cached and cached.token != preview.token
    assert len(transfers.requests) == 1
    with pytest.raises(PermissionError):
        app.lookup_doi(workspace, DOI, online_allowed=False)


def test_reference_saves_full_metadata_deduplicates_and_survives_backup(sample, tmp_path):
    app, workspace, transfers = sample
    preview = lookup(app, workspace)
    reference = app.save_doi_reference(workspace, preview)
    assert reference.doi == DOI and reference.item_type == 'article'
    assert reference.year == '2026' and reference.pages == '101-115'
    assert reference.volume == '7' and reference.issue == '2'
    assert 'Synthetic Academy' in reference.authors
    assert preview.metadata.raw_sha256 in reference.notes
    assert reference.edition_id is None and not app.browse(workspace)
    assert app.save_doi_reference(workspace, preview) == reference
    assert references(app, workspace) == (reference,)
    other = app.create_workspace('Other')
    assert references(app, other) == ()
    checksum = app.backup(tmp_path / 'backup')
    restore_backup(tmp_path / 'backup', tmp_path / 'restored', checksum)
    restored = LibraryApp(tmp_path / 'restored')
    assert references(restored, workspace) == (reference,)
    with pytest.raises(ValueError, match='stale'):
        restored.save_doi_reference(workspace, preview)


def test_stale_forged_other_library_and_archived_preview_cannot_write(sample):
    app, workspace, transfers = sample
    preview = lookup(app, workspace)
    other = app.create_workspace('Other')
    for target, candidate in ((other, preview), (workspace, replace(preview, doi='10.5555/forged')),
                               (workspace, replace(preview, metadata=replace(preview.metadata, title='FORGED')))):
        with pytest.raises(ValueError):
            app.save_doi_reference(target, candidate)
    app.archive_workspace(workspace)
    with pytest.raises(ValueError, match='archived'):
        app.save_doi_reference(workspace, preview)
    assert references(app, other) == ()


def test_metadata_update_preserves_original_and_historical_evidence(sample):
    app, workspace, transfers = sample
    source = app.add_text(workspace, 'Original title', 'Exact authentic quotation.\r\nДжерело.',
        authors=('Original Author',), language='uk', edition='Original edition', volume='I')
    topic = app.create_topic(workspace, 'Evidence')
    hit, = app.search(workspace, 'authentic quotation')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Private note')
    before = app.evidence(workspace, topic)
    original = app.assets.resolve(source['asset']).read_bytes()
    current = app.edition_metadata(workspace, source['edition'])
    preview = lookup(app, workspace)
    app.apply_doi_metadata(workspace, source['edition'], preview, expected_metadata=current)
    after = app.edition_metadata(workspace, source['edition'])
    assert after.title == preview.metadata.title and after.volume == '7'
    assert after.language == 'uk' and after.edition == 'Original edition'
    assert app.assets.resolve(source['asset']).read_bytes() == original
    assert app.evidence(workspace, topic) == before
    assert 'Original title' in app.export_topic(workspace, topic)
    with pytest.raises(ValueError, match='changed'):
        app.apply_doi_metadata(workspace, source['edition'], preview, expected_metadata=current)


def test_cancelled_reference_save_rolls_back(sample):
    app, workspace, transfers = sample
    preview = lookup(app, workspace)
    with pytest.raises(InterruptedError):
        app.save_doi_reference(workspace, preview, cancelled=lambda: True)
    assert references(app, workspace) == ()


def test_download_needs_separate_permission_and_new_folder(sample, tmp_path):
    app, workspace, transfers = sample
    preview = lookup(app, workspace, oa=True)
    assert preview.sources
    for flags in ({}, {'online_allowed': True}, {'rights_confirmed': True},
                  {'online_allowed': 1, 'rights_confirmed': True}):
        with pytest.raises(PermissionError):
            app.acquire_doi_source(workspace, preview, 0, tmp_path / 'download', **flags)
    assert transfers.downloads == []
    target = tmp_path / 'existing'
    target.mkdir()
    (target / 'keep.txt').write_text('untouched')
    with pytest.raises(ValueError, match='new folder'):
        app.acquire_doi_source(workspace, preview, 0, target,
            online_allowed=True, rights_confirmed=True)
    assert transfers.downloads == [] and (target / 'keep.txt').read_text() == 'untouched'


def test_real_pdf_download_import_receipt_dedup_and_backup(sample, tmp_path):
    app, workspace, transfers = sample
    transfers.pdf = pdf_bytes()
    preview = lookup(app, workspace, oa=True)
    collection = app.create_collection(workspace, 'Downloaded papers')
    result = app.acquire_doi_source(workspace, preview, 0, tmp_path / 'Наукова стаття',
        online_allowed=True, rights_confirmed=True, collection=collection)
    assert result.state == 'complete', result.message
    assert result.path.read_bytes() == transfers.pdf
    assert result.path.stat().st_nlink == result.receipt_path.stat().st_nlink == 1
    assert not (result.path.parent / '.acquisition-incomplete').exists()
    receipt = json.loads(result.receipt_path.read_text(encoding='utf-8'))
    assert receipt['sha256'] == sha256(transfers.pdf).hexdigest() == result.sha256
    assert receipt['provider_license'] == 'cc-by'
    assert receipt['provider_version'] == 'acceptedVersion'
    assert receipt['source_text_verified'] is False
    assert 'synthetic-contact' not in result.receipt_path.read_text(encoding='utf-8')
    edition, = app.browse(workspace, collection=collection)
    assert edition.edition_id == result.edition_id
    assert app.assets.resolve(edition.asset).read_bytes() == transfers.pdf
    hit, = app.search(workspace, 'source wording')
    assert hit.verified is False  # DOI and a PDF never approve extracted text.
    reference, = references(app, workspace)
    assert reference.id == result.reference_id and reference.edition_id == edition.edition_id
    assert result.sha256 in reference.notes and 'cc-by' in reference.notes
    second_collection = app.create_collection(workspace, 'Same source another collection')
    duplicate = app.acquire_doi_source(workspace, preview, 0, tmp_path / 'Second receipt',
        online_allowed=True, rights_confirmed=True, collection=second_collection)
    assert duplicate.state == 'duplicate' and duplicate.edition_id == result.edition_id
    assert len(app.browse(workspace)) == len(references(app, workspace)) == 1
    assert app.browse(workspace, collection=second_collection)[0].edition_id == edition.edition_id
    checksum = app.backup(tmp_path / 'source-backup')
    restore_backup(tmp_path / 'source-backup', tmp_path / 'source-restored', checksum)
    restored = LibraryApp(tmp_path / 'source-restored')
    assert result.sha256 in references(restored, workspace)[0].notes
    assert restored.assets.resolve(edition.asset).read_bytes() == transfers.pdf


def test_cancellation_after_transfer_does_not_publish_or_import(sample, tmp_path):
    app, workspace, transfers = sample
    preview = lookup(app, workspace, oa=True)
    cancelled = [False]
    transfers.on_download = lambda: cancelled.__setitem__(0, True)
    target = tmp_path / 'cancelled'
    with pytest.raises(InterruptedError):
        app.acquire_doi_source(workspace, preview, 0, target, online_allowed=True,
            rights_confirmed=True, cancelled=lambda: cancelled[0])
    assert not target.exists() and not app.browse(workspace)
    assert references(app, workspace) == ()
    assert not tuple(tmp_path.glob('.carr-acquire-*'))


def test_revoked_scope_during_transfer_does_not_publish_or_import(sample, tmp_path):
    app, workspace, transfers = sample
    preview = lookup(app, workspace, oa=True)
    transfers.on_download = lambda: app.archive_workspace(workspace)
    target = tmp_path / 'revoked'
    with pytest.raises(ValueError, match='archived'):
        app.acquire_doi_source(workspace, preview, 0, target,
            online_allowed=True, rights_confirmed=True)
    assert not target.exists()


def test_failed_import_keeps_verified_download_with_truthful_partial_result(sample, tmp_path, monkeypatch):
    app, workspace, transfers = sample
    preview = lookup(app, workspace, oa=True)
    def fail(*args, **kwargs):
        raise ValueError('Synthetic parser failure')
    monkeypatch.setattr(app, 'import_file', fail)
    result = app.acquire_doi_source(workspace, preview, 0, tmp_path / 'recovery',
        online_allowed=True, rights_confirmed=True)
    assert result.state == 'downloaded' and result.edition_id is None
    assert result.path.is_file() and result.receipt_path.is_file()
    assert 'did not finish' in result.message and not app.browse(workspace)
    assert result.sha256 == sha256(result.path.read_bytes()).hexdigest()


def test_corrupt_retained_original_is_not_accepted_as_duplicate(sample, tmp_path):
    app, workspace, transfers = sample
    transfers.pdf = pdf_bytes()
    preview = lookup(app, workspace, oa=True)
    first = app.acquire_doi_source(workspace, preview, 0, tmp_path / 'first-source',
        online_allowed=True, rights_confirmed=True)
    assert first.state == 'complete'
    retained = app.assets.resolve(first.sha256)
    retained.write_bytes(b'CORRUPT RETAINED ORIGINAL')
    collection = app.create_collection(workspace, 'Must remain empty')
    second = app.acquire_doi_source(workspace, preview, 0, tmp_path / 'good-recovery-copy',
        online_allowed=True, rights_confirmed=True, collection=collection)
    assert second.state == 'downloaded' and second.edition_id is None
    assert second.path.read_bytes() == transfers.pdf
    with app.read(workspace) as db:
        assert not db.execute('SELECT 1 FROM catalog_membership WHERE workspace=? AND collection=?',
                              (workspace, collection)).fetchone()


def test_unverified_access_claim_cannot_download(sample, tmp_path):
    app, workspace, transfers = sample
    transfers.payloads['unpaywall'] = unpaywall(is_oa=False)
    preview = lookup(app, workspace, oa=True)
    if preview.sources:
        with pytest.raises(ValueError, match='open-access PDF'):
            app.acquire_doi_source(workspace, preview, 0, tmp_path / 'closed',
                online_allowed=True, rights_confirmed=True)
    assert not transfers.downloads


def test_download_publication_on_filesystem_without_hardlinks(sample, tmp_path, monkeypatch):
    from carr_library.acquisition import service
    app, workspace, transfers = sample
    preview = lookup(app, workspace, oa=True)
    def unsupported(*args, **kwargs):
        raise OSError(errno.EOPNOTSUPP, 'Synthetic filesystem has no hard links')
    monkeypatch.setattr(service.os, 'link', unsupported)
    # RetainedAssets has a separate filesystem contract, so this case verifies
    # completed download publication and its truthful import-recovery result.
    monkeypatch.setattr(app, 'import_file', lambda *a, **k: {'state': 'quarantined'})
    result = app.acquire_doi_source(workspace, preview, 0, tmp_path / 'portable-destination',
        online_allowed=True, rights_confirmed=True)
    assert result.state == 'quarantined'
    assert result.sha256 == sha256(result.path.read_bytes()).hexdigest()
    assert result.receipt_path.is_file() and result.path.stat().st_nlink == 1
    assert not (result.path.parent / '.acquisition-incomplete').exists()
    assert not tuple(tmp_path.glob('.carr-acquire-*'))


def test_copy_publication_fallback_never_overwrites_and_cancels_cleanly(tmp_path, monkeypatch):
    from carr_library.acquisition import service
    source = tmp_path / 'source'
    source.write_bytes(b'A' * 200000)
    target = tmp_path / 'target'
    def unsupported(*args, **kwargs):
        raise OSError(errno.EOPNOTSUPP, 'Synthetic filesystem has no hard links')
    monkeypatch.setattr(service.os, 'link', unsupported)
    target.write_bytes(b'EXISTING')
    with pytest.raises(FileExistsError):
        service._publish_file(source, target, lambda: False)
    assert target.read_bytes() == b'EXISTING'
    target.unlink()
    checks = [False, True]
    with pytest.raises(InterruptedError):
        service._publish_file(source, target, lambda: checks.pop(0))
    assert not target.exists() and source.read_bytes() == b'A' * 200000


@pytest.mark.parametrize('name', (
    'CON.research.pdf', 'PRN.paper.backup', 'NUL.metadata.json',
    'COM1.research.pdf', 'LPT9.research.pdf', 'COM\u00b9', 'LPT\u00b2',
    'CONIN$', 'CONOUT$.paper', 'invalid\ud800',
))
def test_nonportable_download_name_is_rejected_before_transfer(sample, tmp_path, name):
    app, workspace, transfers = sample
    preview = lookup(app, workspace, oa=True)
    with pytest.raises(ValueError, match='portable'):
        app.acquire_doi_source(workspace, preview, 0, tmp_path / name,
            online_allowed=True, rights_confirmed=True)
    assert transfers.downloads == []
    assert not app.browse(workspace) and references(app, workspace) == ()
    assert not tuple(tmp_path.glob('.carr-acquire-*'))


@pytest.mark.parametrize('component', ('document.pdf', 'provenance.json'))
@pytest.mark.parametrize('boundary', ('before_move', 'before_completion'))
def test_changed_download_cannot_publish_a_successful_receipt(
        sample, tmp_path, monkeypatch, component, boundary):
    from carr_library.acquisition import service
    app, workspace, transfers = sample
    transfers.pdf = pdf_bytes()
    preview = lookup(app, workspace, oa=True)
    target = tmp_path / 'changed-source'
    changed = []

    def mutate(path):
        original = path.read_bytes()
        if component == 'document.pdf':
            # A different valid PDF version, same byte extent: parser success
            # must not substitute for the acquired source's exact checksum.
            replacement = original.replace(b'%PDF-1.3', b'%PDF-1.7', 1)
            assert replacement != original and len(replacement) == len(original)
        else:
            replacement = original.replace(b'Synthetic railway study',
                                           b'Altered   railway study', 1)
            assert replacement != original and len(replacement) == len(original)
        path.write_bytes(replacement)
        changed.append(path)

    publish = service._publish_file
    sync_directory = service._sync_directory

    def publish_with_change(source, destination, cancelled, **kwargs):
        if boundary == 'before_move' and source.name == component:
            mutate(source)
        return publish(source, destination, cancelled, **kwargs)

    def sync_with_change(path):
        sync_directory(path)
        if (boundary == 'before_completion' and path == target
                and (target / '.acquisition-incomplete').exists() and not changed):
            mutate(target / component)

    monkeypatch.setattr(service, '_publish_file', publish_with_change)
    monkeypatch.setattr(service, '_sync_directory', sync_with_change)
    with pytest.raises((ValueError, RuntimeError), match='changed|verified|checksum'):
        app.acquire_doi_source(workspace, preview, 0, target,
            online_allowed=True, rights_confirmed=True)
    assert len(changed) == 1
    assert not app.browse(workspace) and references(app, workspace) == ()
    assert not target.exists()
    assert not tuple(tmp_path.glob('.carr-acquire-*'))


@pytest.mark.parametrize('component', ('document.pdf', 'provenance.json'))
def test_failed_download_cleanup_preserves_a_replacement_file(sample, tmp_path, monkeypatch, component):
    from carr_library.acquisition import service
    app, workspace, transfers = sample
    preview = lookup(app, workspace, oa=True)
    target = tmp_path / 'replaced-source'
    replacement = tmp_path / 'replacement.bin'
    replacement.write_bytes(b'Independent file that must survive cleanup')
    original_sync = service._sync_directory
    injected = []

    def replace_before_completion(path):
        original_sync(path)
        if path == target and not injected:
            replacement.replace(target / component)
            injected.append(True)

    monkeypatch.setattr(service, '_sync_directory', replace_before_completion)
    with pytest.raises((ValueError, RuntimeError), match='changed|verified|checksum'):
        app.acquire_doi_source(workspace, preview, 0, target,
            online_allowed=True, rights_confirmed=True)
    assert injected and (target / component).read_bytes() == b'Independent file that must survive cleanup'
    assert (target / '.acquisition-incomplete').is_file()
    assert not app.browse(workspace) and references(app, workspace) == ()


def test_post_completion_flush_failure_keeps_the_verified_download(sample, tmp_path, monkeypatch):
    from carr_library.acquisition import service
    app, workspace, transfers = sample
    transfers.pdf = pdf_bytes()
    preview = lookup(app, workspace, oa=True)
    target = tmp_path / 'completed-source'
    original_sync = service._sync_directory

    def fail_after_completion(path):
        if path == target and not (target / '.acquisition-incomplete').exists():
            raise OSError('Synthetic final directory flush failure')
        original_sync(path)

    monkeypatch.setattr(service, '_sync_directory', fail_after_completion)
    with pytest.raises(OSError, match='final directory flush'):
        app.acquire_doi_source(workspace, preview, 0, target,
            online_allowed=True, rights_confirmed=True)
    assert (target / 'document.pdf').read_bytes() == transfers.pdf
    receipt = json.loads((target / 'provenance.json').read_text(encoding='utf-8'))
    assert receipt['sha256'] == sha256(transfers.pdf).hexdigest()
    assert not (target / '.acquisition-incomplete').exists()
    assert not app.browse(workspace) and references(app, workspace) == ()



def _isbn_records(count=2, *, padding=''):
    records = [json.loads(crossref(DOI=f'10.5555/isbn-{index}', ISBN=['9780306406157'],
        title=[f'Deposited chapter {index}'], type='book-chapter',
        link=[{'URL': SOURCE, 'content-type': 'application/pdf'}]))['message']
        for index in range(count)]
    return json.dumps({'status': 'ok', 'message-type': 'work-list', 'padding': padding,
        'message': {'total-results': count, 'items-per-page': 10, 'items': records}}).encode('utf-8')


def test_isbn_lookup_is_explicit_and_selected_reference_uses_current_doi_authority(sample):
    app, workspace, transfers = sample
    app.add_text(workspace, 'PRIVATE TITLE', 'PRIVATE SOURCE MUST NOT BE TRANSMITTED')
    transfers.payloads['crossref'] = _isbn_records()
    with pytest.raises(PermissionError):
        app.lookup_isbn(workspace, '9780306406157')
    assert transfers.requests == transfers.permissions == []
    result = app.lookup_isbn(workspace, 'ISBN-10: 0-306-40615-2', online_allowed=True)
    assert result.isbn == '9780306406157' and result.total_results == 2 and len(result.previews) == 2
    assert 'chapters' in result.coverage and 'not a complete book database' in result.coverage
    assert len(transfers.requests) == 1 and transfers.requests[0].query == (
        ('filter', 'isbn:9780306406157'), ('rows', '10'))
    assert 'PRIVATE' not in repr(transfers.requests)
    assert references(app, workspace) == ()
    selected = result.previews[1]
    saved = app.save_doi_reference(workspace, selected)
    assert saved.doi == selected.doi == '10.5555/isbn-1'
    assert saved.title == 'Deposited chapter 1' and saved.isbn == '9780306406157'
    assert app.save_doi_reference(workspace, selected) == saved
    other = app.save_doi_reference(workspace, result.previews[0])
    assert other.id != saved.id and len(references(app, workspace)) == 2
    assert 'filter=isbn%3A9780306406157' in saved.notes
    assert sha256(transfers.payloads['crossref']).hexdigest() in saved.notes
    assert transfers.downloads == []
    assert transfers.permissions[0].timeout == 60.0
    assert transfers.permissions[0].approved_hosts == ('api.crossref.org',)


def test_isbn_chapter_and_book_previews_keep_forged_other_workspace_and_rights_refusals(sample, tmp_path):
    app, workspace, transfers = sample
    transfers.payloads['crossref'] = _isbn_records()
    result = app.lookup_isbn(workspace, '9780306406157', online_allowed=True)
    selected = result.previews[0]
    other = app.create_workspace('Other ISBN scope')
    for scope, preview in ((other, selected),
            (workspace, replace(selected, doi='10.5555/forged')),
            (workspace, replace(selected, metadata=replace(selected.metadata, title='Forged')))):
        with pytest.raises(ValueError):
            app.save_doi_reference(scope, preview)
    with pytest.raises(ValueError, match='open-access'):
        app.acquire_doi_source(workspace, selected, 0, tmp_path / 'not-created',
            online_allowed=True, rights_confirmed=True)
    assert transfers.downloads == [] and not (tmp_path / 'not-created').exists()
    assert references(app, workspace) == references(app, other) == ()
    app.archive_workspace(workspace)
    with pytest.raises(ValueError, match='archived'):
        app.save_doi_reference(workspace, selected)


def test_all_ten_large_raw_isbn_previews_remain_live_within_the_existing_token_byte_budget(sample):
    app, workspace, transfers = sample
    transfers.payloads['crossref'] = _isbn_records(10, padding='p' * (1900 * 1024))
    assert len(transfers.payloads['crossref']) < 2 * 1024 * 1024
    result = app.lookup_isbn(workspace, '9780306406157', online_allowed=True)
    assert len(result.previews) == 10
    saved = [app.save_doi_reference(workspace, preview) for preview in result.previews]
    assert len({row.doi for row in saved}) == len(references(app, workspace)) == 10
    assert all(preview.metadata.raw_json is transfers.payloads['crossref'] for preview in result.previews)
    assert all(not preview.cached for preview in result.previews)
    assert len(transfers.requests) == 1 and transfers.downloads == []


def test_isbn_cancelled_or_mismatching_response_cannot_register_a_partial_preview(sample, monkeypatch):
    from threading import Event
    from carr_library.acquisition import providers
    app, workspace, transfers = sample
    baseline = lookup(app, workspace)
    service = app._acquisition_service
    before = dict(service._previews)
    transfers.payloads['crossref'] = _isbn_records()
    stop = Event()
    actual = providers._crossref_record
    def after_first(*args, **kwargs):
        value = actual(*args, **kwargs)
        stop.set()
        return value
    with monkeypatch.context() as patch:
        patch.setattr(providers, '_crossref_record', after_first)
        with pytest.raises(InterruptedError):
            app.lookup_isbn(workspace, '9780306406157', online_allowed=True, cancelled=stop.is_set)
    assert service._previews == before and references(app, workspace) == ()
    changed = json.loads(_isbn_records())
    changed['message']['items'][1]['ISBN'] = ['9781861972712']
    transfers.payloads['crossref'] = json.dumps(changed).encode()
    with pytest.raises(ValueError, match='exact requested ISBN'):
        app.lookup_isbn(workspace, '9780306406157', online_allowed=True)
    assert service._previews == before
    assert app.save_doi_reference(workspace, baseline).doi == DOI


def test_isbn_and_doi_share_the_existing_single_lookup_owner(sample):
    app, workspace, transfers = sample
    lock = app._acquisition_service._lookup_lock
    assert lock.acquire(blocking=False)
    try:
        with pytest.raises(ValueError, match='already running'):
            app.lookup_isbn(workspace, '9780306406157', online_allowed=True)
        with pytest.raises(ValueError, match='already running'):
            app.lookup_doi(workspace, DOI, online_allowed=True)
        assert transfers.requests == transfers.permissions == []
    finally:
        lock.release()


@pytest.mark.parametrize('stop_kind', ('cancel', 'archive'))
def test_isbn_preview_inventory_is_atomic_when_permission_changes_at_publication(
        sample, monkeypatch, stop_kind):
    from threading import Event
    from carr_library.acquisition import service as acquisition_service
    app, workspace, transfers = sample
    lookup(app, workspace)
    service = app._acquisition_service
    before = dict(service._previews)
    transfers.payloads['crossref'] = _isbn_records()
    stopped, triggered = Event(), []
    original_size = acquisition_service._preview_bytes

    def change_during_budget(preview):
        if not triggered and preview.doi.startswith('10.5555/isbn-'):
            triggered.append(preview.doi)
            if stop_kind == 'cancel':
                stopped.set()
            else:
                app.archive_workspace(workspace)
        return original_size(preview)

    monkeypatch.setattr(acquisition_service, '_preview_bytes', change_during_budget)
    expected = InterruptedError if stop_kind == 'cancel' else ValueError
    with pytest.raises(expected, match='cancelled|archived'):
        app.lookup_isbn(workspace, '9780306406157', online_allowed=True,
                        cancelled=stopped.is_set)
    assert triggered and service._previews == before
    assert len(transfers.requests) == 2 and transfers.downloads == []


def openalex_payload():
    location = dict(pdf_url=SOURCE, landing_page_url='https://open.example.org/article',
                    is_oa=True, version='acceptedVersion', license='cc-by',
                    source={'display_name': 'Synthetic Review', 'type': 'repository'})
    return json.dumps(dict(id='https://openalex.org/W555555555', doi='https://doi.org/' + DOI,
        title='Synthetic railway study', type='article', publication_year=2026,
        authorships=[{'raw_author_name': 'Olena Shevchenko',
                      'author': {'display_name': 'Olena Shevchenko'}}],
        locations=[location], locations_count=1, primary_location=location)).encode('utf-8')


def test_openalex_uses_existing_consent_scope_cache_and_four_provider_budget(sample):
    app, workspace, transfers = sample
    transfers.payloads['openalex'] = openalex_payload()
    transfers.payloads['europe_pmc'] = json.dumps({
        'hitCount': 1, 'resultList': {'result': [{'doi': DOI, 'title': 'Synthetic railway study'}]}}).encode()
    with pytest.raises(PermissionError):
        app.lookup_doi(workspace, DOI, providers=('openalex',))
    assert transfers.requests == transfers.permissions == []
    preview = app.lookup_doi(workspace, DOI, online_allowed=True, providers=('openalex',))
    assert preview.metadata.provider == 'openalex' and preview.workspace == workspace
    assert transfers.permissions[-1].approved_hosts == ('api.openalex.org',)
    assert transfers.permissions[-1].timeout == 60.0 and transfers.requests[-1].query == ()
    again = app.lookup_doi(workspace, DOI, online_allowed=True, providers=('openalex',))
    assert again.cached and again.token != preview.token
    assert len(transfers.requests) == 1
    with pytest.raises(PermissionError):
        app.lookup_doi(workspace, DOI, providers=('openalex',))
    all_providers = ('crossref', 'unpaywall', 'europe_pmc', 'openalex')
    combined = app.lookup_doi(workspace, DOI, online_allowed=True,
        providers=all_providers, unpaywall_email='explicit@example.org')
    assert tuple(record.provider for record in combined.provider_records) == all_providers
    assert combined.metadata.provider == 'crossref'
    assert tuple(request.provider for request in transfers.requests[1:]) == all_providers
    assert transfers.permissions[-1].timeout == 60.0
    assert not app.browse(workspace) and references(app, workspace) == ()


def test_openalex_selected_pdf_uses_existing_rights_import_and_provenance(sample, tmp_path):
    app, workspace, transfers = sample
    transfers.payloads['openalex'] = openalex_payload()
    transfers.pdf = pdf_bytes()
    preview = app.lookup_doi(workspace, DOI, online_allowed=True, providers=('openalex',))
    target = tmp_path / 'OpenAlex reviewed source'
    with pytest.raises(PermissionError):
        app.acquire_doi_source(workspace, preview, 0, target, online_allowed=True)
    assert transfers.downloads == [] and not target.exists()
    result = app.acquire_doi_source(workspace, preview, 0, target,
                                   online_allowed=True, rights_confirmed=True)
    assert result.state == 'complete', result.message
    assert result.path.read_bytes() == transfers.pdf
    receipt = json.loads(result.receipt_path.read_text(encoding='utf-8'))
    assert receipt['provider_license'] == 'cc-by'
    assert receipt['provider_version'] == 'acceptedVersion'
    assert receipt['source_text_verified'] is False
    assert receipt['sha256'] == sha256(transfers.pdf).hexdigest()
    hit, = app.search(workspace, 'source wording')
    assert hit.verified is False
    edition, = app.browse(workspace)
    assert app.assets.resolve(edition.asset).read_bytes() == transfers.pdf
    reference, = references(app, workspace)
    assert reference.edition_id == edition.edition_id == result.edition_id
    assert len(transfers.downloads) == 1 and transfers.downloads[0] == SOURCE
    assert not (target / '.acquisition-incomplete').exists()


def test_openalex_is_never_queried_by_default_and_wrong_main_doi_cannot_publish_a_preview(sample):
    app, workspace, transfers = sample
    default = lookup(app, workspace)
    assert default.metadata.provider == 'crossref'
    assert [request.provider for request in transfers.requests] == ['crossref']
    assert transfers.permissions[-1].approved_hosts == ('api.crossref.org',)
    service = app._acquisition_service
    before_previews, before_cache = dict(service._previews), dict(service._cache)
    raw = json.loads(openalex_payload())
    raw['doi'] = 'https://doi.org/10.5555/another-publication'
    raw['locations'][0]['doi'] = 'https://doi.org/' + DOI
    transfers.payloads['openalex'] = json.dumps(raw).encode('utf-8')
    with pytest.raises(ValueError, match='exact DOI'):
        app.lookup_doi(workspace, DOI, online_allowed=True, providers=('openalex',))
    assert [request.provider for request in transfers.requests] == ['crossref', 'openalex']
    assert service._previews == before_previews and service._cache == before_cache
    assert transfers.downloads == [] and references(app, workspace) == ()
    assert not app.browse(workspace)
